"""반영 프로필(dev/share): 환경 변수를 읽어 Datadog 정의 파일의 자리표시 값을 만든다.

같은 Datadog org에 개발 repo(dev)와 공유 repo(share)가 각자 모니터·Workflow를 둔다.
- dev  : ENV_INCLUDE 에 든 env(예 arin)만 본다
- share: demo-* 에서 ENV_EXCLUDE 에 든 env를 뺀 나머지를 본다
두 범위가 겹치면 안 되며, 겹침 검사는 datadog_apply.py가 한다.
"""
import json
import re
from dataclasses import dataclass

PROFILE_VARS = ("RINGDOG_PROFILE", "NAME_PREFIX", "HANDLE_PREFIX", "ENV_INCLUDE", "ENV_EXCLUDE",
                "SLACK_MENTION", "SLACK_TEAM_ID", "SLACK_CHANNEL", "GITHUB_REPO")
PROFILES = ("dev", "share")
ENV_ID_RE = re.compile(r"^[a-z][a-z0-9]{1,11}$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
PLACEHOLDER_RE = re.compile(r"<([A-Z_]+)>")


@dataclass(frozen=True)
class Profile:
    name: str
    name_prefix: str
    handle_prefix: str
    include: tuple
    exclude: tuple
    slack_mention: str
    slack_team_id: str
    slack_channel: str
    github_repo: str


def _env_ids(var, raw):
    ids = tuple(x.strip() for x in raw.split(",") if x.strip())
    for i in ids:
        if not ENV_ID_RE.match(i) or i == "demo":
            raise ValueError("%s 값이 env_id 규칙(소문자로 시작하는 2~12자 소문자·숫자, demo 금지)에 맞지 않습니다: '%s'"
                             % (var, i))
    return ids


def load_profile(environ):
    missing = [k for k in PROFILE_VARS if k not in environ]
    if missing:
        raise ValueError("프로필 환경 변수가 없습니다: %s" % ", ".join(missing))
    required = [k for k in PROFILE_VARS if k not in ("ENV_INCLUDE", "ENV_EXCLUDE") and not environ[k].strip()]
    if required:
        raise ValueError("프로필 환경 변수가 비어 있습니다: %s" % ", ".join(required))
    name = environ["RINGDOG_PROFILE"].strip()
    if name not in PROFILES:
        raise ValueError("RINGDOG_PROFILE은 dev 또는 share여야 합니다: '%s'" % name)
    include = _env_ids("ENV_INCLUDE", environ["ENV_INCLUDE"])
    exclude = _env_ids("ENV_EXCLUDE", environ["ENV_EXCLUDE"])
    if bool(include) == bool(exclude):
        raise ValueError("ENV_INCLUDE와 ENV_EXCLUDE 중 정확히 하나만 값을 넣으세요 (개발: INCLUDE, 공유: EXCLUDE)")
    repo = environ["GITHUB_REPO"].strip()
    if not REPO_RE.match(repo):
        raise ValueError("GITHUB_REPO는 owner/name 형식이어야 합니다: '%s'" % repo)
    return Profile(name=name, name_prefix=environ["NAME_PREFIX"].strip(),
                   handle_prefix=environ["HANDLE_PREFIX"].strip(), include=include, exclude=exclude,
                   slack_mention=environ["SLACK_MENTION"].strip(), slack_team_id=environ["SLACK_TEAM_ID"].strip(),
                   slack_channel=environ["SLACK_CHANNEL"].strip(), github_repo=repo)


def env_metric_filter(p):
    """메트릭 쿼리 { } 안에 들어갈 env 조건."""
    if p.include:
        if len(p.include) == 1:
            return "env:demo-%s" % p.include[0]
        return "env IN (%s)" % ",".join("demo-%s" % i for i in p.include)
    return ",".join(["env:demo-*"] + ["!env:demo-%s" % i for i in p.exclude])


def env_search_filter(p):
    """RUM·이벤트 검색 문자열에 들어갈 env 조건."""
    if p.include:
        if len(p.include) == 1:
            return "env:demo-%s" % p.include[0]
        return "(%s)" % " OR ".join("env:demo-%s" % i for i in p.include)
    return " ".join(["env:demo-*"] + ["-env:demo-%s" % i for i in p.exclude])


def workflow_envs(p):
    """Workflow Resolve_env 허용 목록. 공유는 '*'(모든 demo-<id>, 제외 env는 모니터가 걸러 냄)."""
    return ",".join(p.include) if p.include else "*"


def values(p):
    return {
        "NAME_PREFIX": p.name_prefix,
        "HANDLE_PREFIX": p.handle_prefix,
        "ENV_METRIC_FILTER": env_metric_filter(p),
        "ENV_SEARCH_FILTER": env_search_filter(p),
        "SLACK_MENTION": p.slack_mention,
        "SLACK_TEAM_ID": p.slack_team_id,
        "SLACK_CHANNEL": p.slack_channel,
        "GITHUB_REPO": p.github_repo,
        "WORKFLOW_ENVS": workflow_envs(p),
        "PROFILE": p.name,
    }


def render_text(text, vals, keep=()):
    """JSON 원문 속 <NAME> 자리표시를 값으로 바꾼다. 값은 JSON 문자열 안에 안전하게 이스케이프한다.
    keep 에 든 자리표시는 남기고, 그 밖에 값이 없는 자리표시가 남으면 ValueError."""
    keep = set(keep)
    leftover = []

    def sub(m):
        key = m.group(1)
        if key in vals:
            return json.dumps(vals[key], ensure_ascii=False)[1:-1]
        if key not in keep:
            leftover.append(key)
        return m.group(0)

    out = PLACEHOLDER_RE.sub(sub, text)
    if leftover:
        raise ValueError("값이 없는 자리표시가 남았습니다: %s" % ", ".join(sorted(set(leftover))))
    return out
