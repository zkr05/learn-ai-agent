"""个人部署使用的模型配置接口。只公开元数据，不提供明文密钥读取接口。"""

import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response

from note_models import NoteConnection
from profile_store import Profile, ProfileDraft, ProfileRef, ProfileStore


def local_store(request: Request) -> ProfileStore:
    # 仅供本机单用户使用。拦截第三方网页借浏览器访问本机已保存的配置。
    host = request.headers.get("host", "").lower()
    origin = request.headers.get("origin")
    if (not re.fullmatch(r"(127\.0\.0\.1|localhost|\[::1\])(:\d+)?", host)
            or (origin is not None and origin != f"{request.url.scheme}://{host}")
            or request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}):
        raise HTTPException(403, "保存的配置仅供本机同源页面使用。")
    return ProfileStore.from_env()


def resolve_connection(request: Request, connection: NoteConnection | ProfileRef) -> tuple[NoteConnection, str]:
    authorization = request.headers.get("authorization", "")
    if isinstance(connection, ProfileRef):
        if authorization:
            raise HTTPException(422, "使用已保存配置时无需传入密钥。")
        return local_store(request).resolve(connection)
    return connection, authorization


def profile_ref(profile_id: Annotated[str, Path(pattern=r"^[a-f0-9]{32}$")],
                revision: Annotated[int, Query(gt=0)]) -> ProfileRef:
    return ProfileRef(profile_id=profile_id, revision=revision)


router = APIRouter(prefix="/notes/profiles", tags=["模型配置"])
Store = Annotated[ProfileStore, Depends(local_store)]
Reference = Annotated[ProfileRef, Depends(profile_ref)]


@router.get("")
def list_profiles(store: Store, response: Response) -> list[Profile]:
    response.headers["Cache-Control"] = "no-store"
    return store.list_profiles()


@router.post("", status_code=201)
def create_profile(draft: ProfileDraft, request: Request, store: Store) -> Profile:
    return store.save(draft, request.headers.get("authorization", ""))


@router.put("/{profile_id}")
def update_profile(draft: ProfileDraft, request: Request, store: Store, ref: Reference) -> Profile:
    return store.save(draft, request.headers.get("authorization", ""), ref)


@router.delete("/{profile_id}", status_code=204)
def delete_profile(store: Store, ref: Reference) -> Response:
    store.delete(ref)
    return Response(status_code=204)
