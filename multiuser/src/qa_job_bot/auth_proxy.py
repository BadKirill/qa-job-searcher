import os
from ipaddress import IPv6Address, ip_address
from pathlib import Path
from stat import S_ISDIR

from starlette.requests import Request

from qa_job_bot.web_store import StoreError

VERIFIED_CLIENT_IP = "x-getcareer-client-ip"


def validate_auth_socket(socket_path: str) -> None:
    directory = Path(socket_path).parent
    metadata = directory.lstat()
    if (
        not directory.is_absolute()
        or not S_ISDIR(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or metadata.st_mode & 0o027
    ):
        raise ValueError("The web socket requires a private, API-owned proxy directory")


def auth_client_ip(request: Request) -> str:
    client = request.client
    if not request.app.state.trusted_auth_proxy:
        return client.host if client else "unknown"
    addresses = request.headers.getlist(VERIFIED_CLIENT_IP)
    if client is None and len(addresses) == 1 and "%" not in addresses[0]:
        try:
            address = ip_address(addresses[0])
        except ValueError:
            pass
        else:
            if isinstance(address, IPv6Address) and address.ipv4_mapped:
                address = address.ipv4_mapped
            return str(address)
    raise StoreError("Сервис не смог подтвердить адрес подключения. Повторите попытку позже.", 503)
