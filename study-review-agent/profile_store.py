"""单人部署的模型配置。SQLite 只保存随机编号和整条配置的认证密文。"""

import json
import os
import sqlite3
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from note_models import NoteConnection, check_connection_input


class ProfileError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status


class ProfileDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=60)
    connection: NoteConnection


class Profile(ProfileDraft):
    """可返回给网页的字段，不包括密钥和密文。"""
    id: str
    revision: PositiveInt


class ProfileRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    revision: PositiveInt


class ProfileStore:
    def __init__(self, db: Path, key_file: Path):
        self.db = db
        self.key_file = key_file

    @classmethod
    def from_env(cls) -> "ProfileStore":
        return cls(
            Path(os.getenv("STUDY_PROFILE_DB") or Path(__file__).parent / ".local" / "profiles.db").expanduser(),
            Path(os.getenv("STUDY_PROFILE_KEY_FILE") or Path.home() / ".study-review-agent" / "profiles.key").expanduser(),
        )

    @contextmanager
    def _session(self, *, writing: bool = False):
        try:
            self.db.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.db, timeout=5)) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS profiles (id TEXT PRIMARY KEY, payload BLOB NOT NULL)")
                if writing:
                    # 同一个事务内检查版本、重名和写入，避免两个窗口同时覆盖配置。
                    db.execute("BEGIN IMMEDIATE")
                yield db
        except (OSError, sqlite3.Error):
            raise ProfileError(503, "无法读写配置，请检查数据库和密钥目录的权限。") from None

    def _cipher(self, *, first_save: bool = False) -> Fernet:
        if first_save:
            self.key_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                fd = os.open(self.key_file, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
            except FileExistsError:
                pass
            else:
                with os.fdopen(fd, "wb") as output:
                    output.write(Fernet.generate_key())
                    output.flush()
                    os.fsync(output.fileno())
        try:
            return Fernet(self.key_file.read_bytes())
        except (FileNotFoundError, ValueError):
            # 已有记录时不可自动生成新密钥，否则旧密文将无法恢复。
            raise ProfileError(503, "主密钥缺失或无效，请恢复原密钥。已保存的数据保持原样。") from None

    @staticmethod
    def _decode(cipher: Fernet, row: tuple) -> tuple[Profile, str]:
        try:
            data = json.loads(cipher.decrypt(row[1]))
            profile = Profile.model_validate(data["profile"])
            if profile.id != row[0] or not isinstance(data["authorization"], str):
                raise ValueError
            return profile, data["authorization"]
        except (InvalidToken, ValueError, TypeError, KeyError):
            raise ProfileError(503, "配置解密失败，请核对主密钥和数据库备份。") from None

    def list_profiles(self) -> list[Profile]:
        with self._session() as db:
            rows = db.execute("SELECT id, payload FROM profiles ORDER BY rowid").fetchall()
            if not rows:
                return []
            cipher = self._cipher()
            return [self._decode(cipher, row)[0] for row in rows]

    def _read(self, db: sqlite3.Connection, ref: ProfileRef) -> tuple[Profile, str]:
        row = db.execute("SELECT id, payload FROM profiles WHERE id = ?", (ref.profile_id,)).fetchone()
        if not row:
            raise ProfileError(404, "配置已删除，请重新选择。")
        profile, authorization = self._decode(self._cipher(), row)
        if profile.revision != ref.revision:
            raise ProfileError(409, "配置已在另一窗口更新，请重新加载配置。")
        return profile, authorization

    def resolve(self, ref: ProfileRef) -> tuple[NoteConnection, str]:
        with self._session() as db:
            profile, authorization = self._read(db, ref)
            return profile.connection, authorization

    def save(self, draft: ProfileDraft, authorization: str, ref: ProfileRef | None = None) -> Profile:
        with self._session(writing=True) as db:
            if ref:
                old, saved_auth = self._read(db, ref)
                if (old.connection.mode, old.connection.base_url) != (draft.connection.mode, draft.connection.base_url):
                    raise ProfileError(422, "更换服务地址时请新建配置，并重新输入该服务的密钥。")
                authorization = authorization or saved_auth
            try:
                check_connection_input(draft.connection, authorization)
            except ValueError as error:
                raise ProfileError(422, str(error)) from None
            if not draft.connection.model:
                raise ProfileError(422, "请填写模型名称。")
            rows = db.execute("SELECT id, payload FROM profiles").fetchall()
            cipher = self._cipher(first_save=not rows)
            for row in rows:
                current, _ = self._decode(cipher, row)
                if current.name.casefold() == draft.name.casefold() and (not ref or current.id != ref.profile_id):
                    raise ProfileError(409, "配置名称已存在，请换个名称。")
            profile = Profile(id=ref.profile_id if ref else uuid.uuid4().hex,
                              revision=ref.revision + 1 if ref else 1, **draft.model_dump())
            # 把地址、模型和密钥放进同一份密文，避免单独修改密钥去向。
            data = json.dumps({"profile": profile.model_dump(), "authorization": authorization}).encode()
            db.execute("INSERT INTO profiles (id, payload) VALUES (?, ?) "
                       "ON CONFLICT(id) DO UPDATE SET payload = excluded.payload",
                       (profile.id, cipher.encrypt(data)))
            return profile

    def delete(self, ref: ProfileRef) -> None:
        with self._session(writing=True) as db:
            self._read(db, ref)
            db.execute("DELETE FROM profiles WHERE id = ?", (ref.profile_id,))
