import json
import sys
from pathlib import Path

import pytest

from cliphunter.application.imports import DownloadFailed
from cliphunter.infrastructure.downloader import YtDlpDownloader, explain

FAKE_YTDLP = r"""
import json, pathlib, sys
args = sys.argv[1:]
log = pathlib.Path(__file__).with_suffix(".log")
previous = log.read_text() if log.exists() else ""
log.write_text(previous + json.dumps(args) + "\n")
info = json.loads(pathlib.Path(__file__).with_suffix(".json").read_text())
if "--dump-single-json" in args:
    if info.get("_fail"):
        sys.stderr.write(info["_fail"])
        sys.exit(1)
    print(json.dumps(info))
else:
    template = args[args.index("--output") + 1]
    path = pathlib.Path(template.replace("%(ext)s", info.get("_ext", "mp4")))
    if info.get("_size"):
        path.write_bytes(b"x" * info["_size"])
    print(path)
"""


def downloader(tmp_path: Path, info: dict[str, object], **options: object) -> YtDlpDownloader:
    script = tmp_path / "fake_ytdlp.py"
    script.write_text(FAKE_YTDLP)
    script.with_suffix(".json").write_text(json.dumps(info))
    return YtDlpDownloader(
        format="best",
        max_bytes=int(options.get("max_bytes", 1000)),  # type: ignore[call-overload]
        max_duration=3600,
        command=(sys.executable, str(script)),
        resolve=lambda host: public_address(host),
    )


async def public_address(host: str) -> list[str]:
    return ["10.1.2.3"] if "nip.io" in host else ["93.184.215.14"]


@pytest.mark.anyio
async def test_probe_then_download_from_saved_info(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    info = {"title": "Стрим", "duration": 1200, "_size": 10, "extractor_key": "TwitchVod"}
    result = await downloader(tmp_path, info).download("https://twitch.tv/videos/1", work)
    assert result.title == "Стрим" and result.path == (work / "source.mp4").resolve()
    probe, fetch = [
        json.loads(line) for line in (tmp_path / "fake_ytdlp.log").read_text().splitlines()
    ]
    assert probe[-2:] == ["--", "https://twitch.tv/videos/1"]
    assert "default,-generic,-Mediasite.*" in probe and "--ignore-config" in probe
    assert "--load-info-json" in fetch and "https://twitch.tv/videos/1" not in fetch
    assert fetch[fetch.index("--concurrent-fragments") + 1] == "8"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("info", "message"),
    [
        ({"duration": 7200}, "длиннее"),
        ({"is_live": True}, "прямой эфир"),
        ({"_type": "playlist"}, "плейлист"),
        ({"_size": 2000}, "размера"),
        ({"_fail": "ERROR: Unsupported URL: https://example.com"}, "не поддерживается"),
        ({"_fail": "ERROR: No suitable extractor found for URL x"}, "не поддерживается"),
        ({"_fail": "ERROR: [youtube] x: Private video"}, "закрыто"),
    ],
)
async def test_rejections_have_clear_messages(
    tmp_path: Path, info: dict[str, object], message: str
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    with pytest.raises(DownloadFailed, match=message):
        await downloader(tmp_path, {"title": "x", "_size": 10, **info}).download(
            "https://example.com/v", work
        )


def test_unknown_errors_do_not_leak_details() -> None:
    message = explain(b"ERROR: secret-token=abc failed at https://internal")
    assert "secret" not in message and "internal" not in message


@pytest.mark.anyio
async def test_public_name_resolving_to_private_address_is_rejected(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    with pytest.raises(DownloadFailed, match="локальные"):
        await downloader(tmp_path, {"title": "x", "_size": 10}).download(
            "http://172.18.0.5.nip.io/Mediasite/Play/2db6c271681e4f199af3c60d1f82869b1d", work
        )
    assert not (tmp_path / "fake_ytdlp.log").exists(), "yt-dlp must not run"


def test_mediasite_and_generic_extractors_are_disabled(tmp_path: Path) -> None:
    options = downloader(tmp_path, {})._common_options(tmp_path)
    assert options[options.index("--use-extractors") + 1] == "default,-generic,-Mediasite.*"


@pytest.mark.anyio
async def test_estimated_size_over_limit_is_rejected_before_download(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    with pytest.raises(DownloadFailed, match="1000 МБ|размера"):
        await downloader(tmp_path, {"title": "x", "filesize_approx": 5000}).download(
            "https://twitch.tv/videos/1", work
        )
