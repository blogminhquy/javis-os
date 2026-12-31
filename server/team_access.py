"""What a signed-in person who is not the owner may do on the Team page (2026-12-31): one decision for every route.

The Team page is one page for everyone. The owner uses the `/teams` routes; a person uses the same paths under `/me`
(`GET /teams/{team_id}/messages` and `GET /me/teams/{team_id}/messages`), answered in the same shapes and cleaned for
them (team_member_api.py). This table says what each of the owner's routes needs from a person:

- an action of `access.TEAM_ACTIONS` ("enter", "send", "files", "agents", "people", "chat", "manage"): the route has a
  twin under `/me`, and the person needs that action in THAT team (team_people.rights, asked again on every call);
- SEE: any of "enter", "people" and "manage" (whoever runs a team may open its settings without reading its chat);
- LIST: the answer is made of the person's own teams, nothing to ask first;
- CLOSED: not open to anyone but the owner. This is the answer for a route that is not in the table too.

A new Team route therefore starts closed to staff. tests/python/test_team_access.py goes red for a Team route with no
line here, for a twin that is missing, and for a `/me/teams` route that was registered without asking this table, so
whoever adds a Team feature decides in the same change who gets it.

Why jobs, approvals, the working folder and the like are CLOSED: an AI coworker working on a team job runs with the
owner's rights on the owner's machine. Handing out the button that starts one would hand out the machine.
"""
from __future__ import annotations

import access

SEE, LIST, CLOSED = "see", "list", "closed"
NEEDS = access.TEAM_ACTIONS + (SEE, LIST, CLOSED)

ROUTES = {
    # the list and the team
    "GET /teams": LIST,
    "GET /teams/unread": LIST,
    "POST /teams": "manage",                                        # of the brain the new team belongs to
    "GET /teams/{team_id}": SEE,
    "PATCH /teams/{team_id}": "manage",
    "DELETE /teams/{team_id}": "manage",
    "POST /teams/{team_id}/members": "manage",
    "DELETE /teams/{team_id}/members/{agent_key}": "manage",
    "POST /teams/{team_id}/leader": "manage",
    # the chat
    "GET /teams/{team_id}/messages": "enter",
    "POST /teams/{team_id}/messages": "send",
    "GET /teams/{team_id}/search": "enter",
    "POST /teams/{team_id}/messages/{message_id}/takedown": "enter",    # one's own; another's needs "chat"
    "GET /teams/{team_id}/shared": "enter",
    "GET /teams/{team_id}/shared/{file_id}": "enter",
    "POST /teams/{team_id}/opened": "enter",
    "POST /teams/{team_id}/mute": "enter",
    "GET /teams/{team_id}/queue": "enter",                          # titles and where they stand, nothing else
    # the people
    "GET /teams/{team_id}/people": SEE,
    "POST /teams/{team_id}/people": "people",
    "DELETE /teams/{team_id}/people/{user_id}": "people",
    "POST /teams/{team_id}/people/{user_id}/role": "manage",
    # the owner's alone
    "GET /teams/{team_id}/export": CLOSED,
    "POST /teams/import": CLOSED,
    "POST /teams/{team_id}/pin": CLOSED,                            # the order of the owner's list
    "POST /teams/{team_id}/files": CLOSED,                          # documents every AI turn of the team reads
    "POST /teams/{team_id}/caps": CLOSED,
    "POST /teams/{team_id}/authority": CLOSED,
    "POST /teams/{team_id}/work_mode": CLOSED,
    "POST /teams/{team_id}/members/{agent_key}/managed": CLOSED,
    "POST /teams/{team_id}/messages/{message_id}/reaction": CLOSED,  # teaches the owner's coworkers
    "POST /teams/{team_id}/messages/{message_id}/replies/{agent_key}/retry": CLOSED,
    "POST /teams/{team_id}/messages/{message_id}/accept": CLOSED,
    "POST /teams/{team_id}/messages/{message_id}/reject": CLOSED,
    "POST /teams/{team_id}/messages/{message_id}/decision": CLOSED,
    "GET /teams/{team_id}/turns": CLOSED,
    "GET /teams/{team_id}/usage": CLOSED,
    "GET /teams/{team_id}/tasks/{task_id}": CLOSED,
    "GET /teams/{team_id}/tasks/{task_id}/usage": CLOSED,
    "GET /teams/{team_id}/tasks/{task_id}/acceptance": CLOSED,
    "PUT /teams/{team_id}/tasks/{task_id}/acceptance": CLOSED,
    "POST /teams/{team_id}/tasks/{task_id}/acceptance/decide": CLOSED,
    "POST /teams/{team_id}/tasks/{task_id}/amend": CLOSED,
    "POST /teams/{team_id}/tasks/{task_id}/answer": CLOSED,
    "POST /teams/{team_id}/tasks/{task_id}/cancel": CLOSED,
    "POST /teams/{team_id}/tasks/{task_id}/extend": CLOSED,
    "POST /teams/{team_id}/tasks/{task_id}/unblock": CLOSED,
    "POST /teams/{team_id}/queue/{task_id}/priority": CLOSED,
    "GET /teams/{team_id}/approvals": CLOSED,
    "POST /teams/{team_id}/approvals/{approval_id}/decide": CLOSED,
    "GET /teams/{team_id}/quality-policy": CLOSED,
    "PUT /teams/{team_id}/quality-policy": CLOSED,
    "GET /teams/{team_id}/acceptance-template": CLOSED,
    "PUT /teams/{team_id}/acceptance-template": CLOSED,
    "GET /teams/{team_id}/mandate": CLOSED,
    "PUT /teams/{team_id}/mandate": CLOSED,
    "POST /teams/{team_id}/mandate/status": CLOSED,
    "GET /teams/{team_id}/mandate/trace/{opp_id}": CLOSED,
    "POST /teams/{team_id}/mandate/opportunities/{opp_id}/decide": CLOSED,
}

# The `/me/teams` routes the owner's page has no twin of: the owner uploads through its own chat box, is in every team
# and never leaves one.
PERSON_ONLY = {
    "POST /me/teams/{team_id}/uploads": "files",
    "GET /me/teams/{team_id}/picture/{name}": SEE,       # the pictures of the team and of its AI coworkers
    "GET /me/teams/agents": LIST,                        # AI coworkers of a brain the account runs, to put in a team
    "POST /me/teams/{team_id}/read": "enter",
    "POST /me/teams/{team_id}/leave": SEE,
    "POST /me/teams/{team_id}/join": "manage",           # whoever runs a team puts itself in, said in the chat
}


def need(key: str) -> str:
    """What a person needs for the owner's route `key` ("GET /teams/{team_id}"), CLOSED for one nobody decided on."""
    return ROUTES.get(str(key or ""), CLOSED)


def need_for_person(key: str) -> str:
    """The same for a `/me/teams...` route."""
    key = str(key or "")
    if key in PERSON_ONLY:
        return PERSON_ONLY[key]
    method, _, path = key.partition(" ")
    return need(f"{method} {path[3:]}") if path.startswith("/me/teams") else CLOSED


def open_to_people() -> list:
    """Every route key a person has, under /me, in a fixed order (route_access.json and account-mode.js list the same)."""
    twins = [f"{k.split(' ', 1)[0]} /me{k.split(' ', 1)[1]}" for k, v in ROUTES.items() if v != CLOSED]
    return sorted(twins + list(PERSON_ONLY))


def holds(rights: dict, what: str) -> bool:
    """Do these rights (team_people.rights) cover `what`."""
    rights = rights if isinstance(rights, dict) else {}
    if what == LIST:
        return True
    if what == SEE:
        return any(rights.get(a) is True for a in ("enter", "people", "manage"))
    return what in access.TEAM_ACTIONS and rights.get(what) is True
