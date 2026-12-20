"""Keep private text out of the application's default HTTP access log.

- Spoken TTS text: `/tts?text=...` is logged as `/tts`.
- Invite links (2026-12-20, invites.py): the token travels in the URL fragment (`/invite#<token>`), which a browser never
  sends, so it never reaches this log. As defence in depth any other `/invite/<anything>` is logged as `/invite/-`
  (an old or hand-made link with the token in the path), and the query of every `/invite` address is dropped.
  `/invite/redeem` stays readable: its token is in the body.
"""
import logging

INVITE = '/invite'
INVITE_REDEEM = '/invite/redeem'


def masked_target(target: str) -> str:
    """The request target as the access log may show it."""
    path = target.partition('?')[0]
    if path == '/tts':
        return '/tts'
    if path == INVITE or path == INVITE_REDEEM:
        return path
    if path.startswith(INVITE + '/'):
        return INVITE + '/-'
    return target


class VoiceAccessFilter(logging.Filter):
    def filter(self, record):
        # Uvicorn access records: client, method, path with query, HTTP version, status.
        if isinstance(record.args, tuple) and len(record.args) == 5:
            client, method, target, version, status = record.args
            if isinstance(target, str):
                safe = masked_target(target)
                if safe != target:
                    record.args = (client, method, safe, version, status)
        return True


def install():
    logger = logging.getLogger('uvicorn.access')
    if not any(isinstance(f, VoiceAccessFilter) for f in logger.filters):
        logger.addFilter(VoiceAccessFilter())
