"""最小の HTTP transport（urllib）。試験では同じ呼び出し形の fake に差し替える。"""

from __future__ import annotations

import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import BinaryIO, Callable, Protocol, Union

Body = Union[bytes, BinaryIO, None]


@dataclass
class HttpResponse:
    status: int
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""

    def header(self, name: str) -> str | None:
        lname = name.lower()
        for k, v in self.headers.items():
            if k.lower() == lname:
                return v
        return None


class HttpTransport(Protocol):
    def __call__(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        body: Body = None,
        timeout: float = 60.0,
    ) -> HttpResponse: ...


class TransportError(OSError):
    """接続断・タイムアウトなど、HTTP 応答を得られなかった失敗。"""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """resumable upload の 308 は redirect ではなく「途中まで受信」。追わずに応答として返す。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def urllib_transport(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    body: Body = None,
    timeout: float = 60.0,
) -> HttpResponse:
    """HTTP 応答は status にかかわらず HttpResponse で返す。応答が無いときだけ TransportError。"""
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with _OPENER.open(req, timeout=timeout) as resp:  # noqa: S310 (https only by callers)
            return HttpResponse(resp.status, dict(resp.headers.items()), resp.read())
    except urllib.error.HTTPError as exc:
        return HttpResponse(exc.code, dict(exc.headers.items()) if exc.headers else {}, exc.read() or b"")
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise TransportError(str(exc)) from exc


SleepFn = Callable[[float], None]
