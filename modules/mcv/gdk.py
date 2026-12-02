from typing import Any

from core.logger import Logger
from core.utils.http import get_url
from modules.oauth.microsoft import get_microsoft_xsts_authorization

GDK_RELEASE_CONTENT_ID = "7792d9ce-355a-493c-afbd-768f4a77c3b0"
GDK_PREVIEW_CONTENT_ID = "98bd2335-9b01-4e4c-bd05-ccc01614078b"


def _format_gdk_version(version: str) -> str:
    parts = version.split(".")
    if len(parts) != 4:
        return version

    if parts[3] == "70":
        third = parts[2]
        if len(third) <= 2:
            parts[2] = "0"
            parts[3] = str(int(third))
        else:
            parts[2] = str(int(third[:-2]))
            parts[3] = third[-2:]
    elif parts[3] == "0":
        third = parts[2]
        if len(third) <= 2:
            parts[2] = "0"
            parts[3] = str(int(third))
        else:
            parts[2] = str(int(third[:-2]))
            parts[3] = str(int(third[-2:]))

    parts = [str(int(part)) if part.isdigit() else part for part in parts]
    return ".".join(parts)


def _parse_gdk_filename(file_name: str) -> str | None:
    file_name = file_name.rsplit("/", 1)[-1]
    if not file_name.lower().endswith(".msixvc"):
        return None

    parts = [part for part in file_name[:-7].split("_") if part]
    if len(parts) < 4:
        return None
    return _format_gdk_version(parts[1])


def _get_latest_gdk_version(package_files: list[dict[str, Any]]) -> str | None:
    versions = set()
    for package in package_files:
        if not isinstance(package, dict):
            continue
        version = _parse_gdk_filename(str(package.get("FileName", "") or ""))
        if version:
            versions.add(version)

    if not versions:
        return None

    return max(versions, key=lambda version: tuple(int(part) for part in version.split(".")))


async def get_gdk_version(release_type: str = "release") -> str | None:
    content_ids = {
        "release": GDK_RELEASE_CONTENT_ID,
        "preview": GDK_PREVIEW_CONTENT_ID,
    }
    content_id = content_ids.get(release_type)
    if not content_id:
        return None

    auth = await get_microsoft_xsts_authorization()
    if not auth:
        return None

    try:
        data = await get_url(
            f"https://packagespc.xboxlive.com/GetBasePackage/{content_id}",
            headers={"Authorization": auth["authorization"]},
            fmt="json",
            logging_err_resp=False,
        )
        return _get_latest_gdk_version(data.get("PackageFiles", []))
    except Exception:
        if await get_microsoft_xsts_authorization():
            Logger.exception()

    return None
