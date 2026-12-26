"""Post schema, lifecycle rules, fingerprint, and configuration validation."""

import copy
import errno
import json
import os
import random
import threading
from importlib import resources

import pytest
import yaml

from howlwriter.linkedin.config import (
    CONFIG_SCHEMA,
    DEFAULTS,
    MAX_CONFIG_BYTES,
    ConfigError,
    _UniqueKeySafeLoader,
    load_config,
    parse_config,
    render_default_config,
)
from howlwriter.linkedin.models import (
    ALLOWED_TRANSITIONS,
    IllegalTransitionError,
    LifecycleState,
    MediaRef,
    Post,
    PostValidationError,
    content_fingerprint,
    require_transition,
)
from tests.linkedin.helpers import SHA, approved_post

S = LifecycleState
FP = "sha256:" + "b" * 64


def valid_document(service) -> dict:
    existing = service.store.load_snapshot().posts
    if existing:
        return existing[0].to_dict()
    return approved_post(service, "Schema subject", "2026-11-20").to_dict()


def _schema(name: str) -> dict:
    return json.loads(resources.files("howlwriter.schemas").joinpath(name).read_text(encoding="utf-8"))


# Mutations that both the JSON Schema and the run time parser must reject.
STRUCTURAL_DEFECTS = {
    "unknown key": lambda d: d.update(extra=1),
    "missing key": lambda d: d.pop("history"),
    "wrong schema": lambda d: d.update(schema="howlwriter.linkedin_post/v2"),
    "uppercase id": lambda d: d.update(id="Bad_ID"),
    "negative revision": lambda d: d.update(revision=-1),
    "boolean revision": lambda d: d.update(revision=True),
    "blank title": lambda d: d.update(title="   "),
    "multi line title": lambda d: d.update(title="a\nb"),
    "numeric text": lambda d: d.update(text=5),
    "oversized text": lambda d: d.update(text="x" * 20001),
    "http url": lambda d: d.update(urls=["http://example.com/a"]),
    "duplicate urls": lambda d: d.update(urls=["https://example.com/a", "https://example.com/a"]),
    "url with whitespace": lambda d: d.update(urls=["https://example.com/a b"]),
    "media traversal": lambda d: d.update(media=[{"path": "media/../x.png", "sha256": SHA, "alt_text": "x"}]),
    "media outside media dir": lambda d: d.update(media=[{"path": "posts/x.png", "sha256": SHA, "alt_text": "x"}]),
    "media without alt text": lambda d: d.update(media=[{"path": "media/x.png", "sha256": SHA, "alt_text": " "}]),
    "two media": lambda d: d.update(media=[{"path": f"media/{n}.png", "sha256": SHA, "alt_text": "x"} for n in "ab"]),
    "timestamp with offset": lambda d: d.update(created_at="2026-11-16T07:00:00-05:00"),
    "bad date shape": lambda d: d.update(scheduled_date="20261120"),
    "bad time": lambda d: d.update(scheduled_time="24:00"),
    "unknown state": lambda d: d.update(state="LIVE"),
    "short fingerprint": lambda d: d.update(content_fingerprint="sha256:abc"),
    "approval ref extra key": lambda d: d["approval_ref"].update(by="someone"),
    "approval ref absolute path": lambda d: d["approval_ref"].update(path="/etc/passwd"),
    "attempt bad outcome": lambda d: d.update(
        attempts=[{"attempt_id": "attempt-001", "started_at": d["created_at"], "content_fingerprint": FP,
                   "outcome": "MAYBE", "finished_at": None, "detail": ""}]
    ),
    "history not a list": lambda d: d.update(history={}),
    "history missing actor": lambda d: d.update(history=[{"at": d["created_at"], "action": "x", "detail": ""}]),
    "not an object": None,
}

# Defects only the run time parser catches (it is stricter than the schema by design).
SEMANTIC_DEFECTS = {
    "impossible date": lambda d: d.update(scheduled_date="2026-02-30"),
    "unknown timezone": lambda d: d.update(timezone="Mars/Olympus"),
    "approved without approval": lambda d: d.update(approval_ref=None),
    "scheduled without date": lambda d: d.update(state="SCHEDULED", scheduled_date=None),
    "published without id": lambda d: d.update(state="PUBLISHED"),
    "linkedin id on a draft": lambda d: d.update(state="DRAFT", linkedin_post_id="urn:li:share:9"),
    "publishing without intent": lambda d: d.update(state="PUBLISHING"),
    "updated before created": lambda d: d.update(updated_at="2020-01-01T00:00:00Z"),
    "pending attempt on approved post": lambda d: d.update(
        attempts=[{"attempt_id": "attempt-001", "started_at": d["created_at"], "content_fingerprint": FP,
                   "outcome": "PENDING", "finished_at": None, "detail": ""}]
    ),
}


def _mutated(service, mutate):
    if mutate is None:
        return ["not", "an", "object"]
    document = copy.deepcopy(valid_document(service))
    mutate(document)
    return document


@pytest.mark.parametrize("name", sorted(STRUCTURAL_DEFECTS))
def test_parser_rejects_structural_defects(service, name):
    with pytest.raises(PostValidationError):
        Post.from_dict(_mutated(service, STRUCTURAL_DEFECTS[name]))


@pytest.mark.parametrize("name", sorted(SEMANTIC_DEFECTS))
def test_parser_rejects_lifecycle_and_semantic_defects(service, name):
    with pytest.raises(PostValidationError):
        Post.from_dict(_mutated(service, SEMANTIC_DEFECTS[name]))


def test_parser_reports_every_problem_at_once(service):
    document = valid_document(service)
    document.update(id="BAD", title="", state="LIVE")
    with pytest.raises(PostValidationError) as caught:
        Post.from_dict(document)
    assert len(caught.value.problems) == 3


def test_json_schema_and_parser_agree(service):
    """Contract: the schema accepts what the parser accepts and rejects every structural defect."""
    jsonschema = pytest.importorskip("jsonschema")
    schema = _schema("howlwriter.linkedin_post.v1.schema.json")
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator(schema)
    valid = valid_document(service)
    assert Post.from_dict(valid).to_dict() == valid
    assert validator.is_valid(valid)
    for name, mutate in STRUCTURAL_DEFECTS.items():
        assert not validator.is_valid(_mutated(service, mutate)), name


def test_config_schema_matches_defaults_and_rejects_bad_values():
    jsonschema = pytest.importorskip("jsonschema")
    schema = _schema("howlwriter.linkedin_publisher_config.v1.schema.json")
    validator = jsonschema.Draft202012Validator(schema)
    assert validator.is_valid({"schema": CONFIG_SCHEMA, **DEFAULTS})
    assert {key: spec["default"] for key, spec in schema["properties"].items() if "default" in spec} == DEFAULTS
    assert not validator.is_valid({"schema": CONFIG_SCHEMA, "max_posts_per_day": 2})
    assert not validator.is_valid({"schema": CONFIG_SCHEMA, "surprise": True})


def test_round_trip_is_lossless(service):
    post = approved_post(service, "Round trip", "2026-11-20", "09:00")
    assert Post.from_dict(json.loads(post.to_json())) == post


# Fingerprint


def test_fingerprint_changes_with_text_links_and_media():
    media = (MediaRef("media/a.png", SHA, "A chart"),)
    base = content_fingerprint("Hello", ("https://example.com/a",), media)
    assert base == content_fingerprint("Hello", ("https://example.com/a",), media)
    changed = [
        content_fingerprint("Hello.", ("https://example.com/a",), media),
        content_fingerprint("Hello ", ("https://example.com/a",), media),
        content_fingerprint("Hello", ("https://example.com/b",), media),
        content_fingerprint("Hello", (), media),
        content_fingerprint("Hello", ("https://example.com/a",), ()),
        content_fingerprint("Hello", ("https://example.com/a",), (MediaRef("media/a.png", "c" * 64, "A chart"),)),
        content_fingerprint("Hello", ("https://example.com/a",), (MediaRef("media/a.png", SHA, "Another"),)),
    ]
    assert base not in changed and len(set(changed)) == len(changed)


def test_fingerprint_ignores_schedule_and_title(service):
    post = approved_post(service, "Stable", "2026-11-20")
    moved = service.reschedule(
        post.id, actor="tester", new_date="2026-11-25", new_time="09:00", authorized=True
    )
    retitled = service.update_content(post.id, actor="tester", title="A new internal title")
    assert post.computed_fingerprint() == moved.computed_fingerprint() == retitled.computed_fingerprint()
    assert retitled.approval_is_current and retitled.state is S.APPROVED


def test_fingerprint_is_stable_across_unicode_and_key_order():
    text = "Café \U0001f680 naïve"
    assert content_fingerprint(text, (), ()) == content_fingerprint(text, [], [])
    assert content_fingerprint(text, (), ()) != content_fingerprint("Café \U0001f680 naïve", (), ())


# Lifecycle


def test_every_transition_outside_the_table_is_refused():
    for current in S:
        for target in S:
            if target in ALLOWED_TRANSITIONS[current]:
                require_transition(current, target)
            else:
                with pytest.raises(IllegalTransitionError):
                    require_transition(current, target)


def test_lifecycle_safety_properties():
    assert ALLOWED_TRANSITIONS[S.ARCHIVED] == frozenset()
    assert ALLOWED_TRANSITIONS[S.UNCERTAIN] == {S.PUBLISHED, S.FAILED}
    assert ALLOWED_TRANSITIONS[S.PUBLISHED] == {S.ARCHIVED}
    # Only PUBLISHING can lead to PUBLISHED, apart from human reconciliation of UNCERTAIN.
    assert {s for s in S if S.PUBLISHED in ALLOWED_TRANSITIONS[s]} == {S.PUBLISHING, S.UNCERTAIN}
    assert {s for s in S if S.PUBLISHING in ALLOWED_TRANSITIONS[s]} == {S.SCHEDULED}
    assert {s for s in S if S.APPROVED in ALLOWED_TRANSITIONS[s]} == {S.READY_FOR_REVIEW, S.SCHEDULED}


def test_random_walks_never_reach_published_without_publishing():
    rng = random.Random(20261116)
    for _ in range(300):
        state, path = S.DRAFT, [S.DRAFT]
        for _ in range(25):
            options = sorted(ALLOWED_TRANSITIONS[state], key=lambda s: s.value)
            if not options:
                break
            state = rng.choice(options)
            path.append(state)
        for index, visited in enumerate(path):
            if visited is S.PUBLISHED:
                assert path[index - 1] in (S.PUBLISHING, S.UNCERTAIN)
                assert S.PUBLISHING in path[:index]


# Configuration


def test_default_config_file_is_valid_and_safe():
    config = parse_config(yaml.safe_load(render_default_config()))
    assert config.to_dict() == {"schema": CONFIG_SCHEMA, **DEFAULTS}
    assert config.publishing_enabled is False and config.dry_run is True
    assert config.timezone == "America/Detroit" and config.default_publish_time == "08:30"


def test_missing_keys_take_defaults():
    assert parse_config({"schema": CONFIG_SCHEMA}).allowed_publish_times == ("08:30", "09:00")


@pytest.mark.parametrize(
    "override, fragment",
    [
        ({"default_publish_time": "10:15"}, "not one of the supported slots"),
        ({"allowed_publish_times": []}, "allowed_publish_times"),
        ({"allowed_publish_times": ["08:30", "08:30"]}, "unique"),
        ({"allowed_publish_times": ["8:30"]}, "HH:MM"),
        ({"timezone": "Detroit"}, "timezone"),
        ({"max_posts_per_day": 2}, "max_posts_per_day"),
        ({"max_posts_per_day": 0}, "max_posts_per_day"),
        ({"max_posts_per_day": True}, "max_posts_per_day"),
        ({"publishing_enabled": "yes"}, "publishing_enabled"),
        ({"dry_run": 0}, "dry_run"),
        ({"max_lateness_minutes": 100000}, "max_lateness_minutes"),
        ({"surprise": 1}, "unknown key"),
        ({"schema": "other/v1"}, "schema"),
    ],
)
def test_invalid_config_is_rejected(override, fragment):
    with pytest.raises(ConfigError) as caught:
        parse_config({"schema": CONFIG_SCHEMA, **override})
    assert fragment in str(caught.value)


def test_unquoted_yaml_time_is_rejected_with_a_hint():
    """YAML 1.1 reads an unquoted 9:00 as the number 540. That must never become a schedule."""
    data = yaml.safe_load(f"schema: {CONFIG_SCHEMA}\ndefault_publish_time: 9:00\nallowed_publish_times: [9:00]\n")
    assert data["default_publish_time"] == 540
    with pytest.raises(ConfigError) as caught:
        parse_config(data)
    assert "quotes" in str(caught.value)


def test_config_must_be_a_mapping():
    with pytest.raises(ConfigError):
        parse_config(["timezone"])


def test_load_config_reads_valid_file(tmp_path):
    path = tmp_path / "publisher.yaml"
    path.write_text(render_default_config(), encoding="utf-8")
    config = load_config(path)
    assert config.to_dict() == {"schema": CONFIG_SCHEMA, **DEFAULTS}


def test_load_config_accepts_exact_max_config_bytes(tmp_path):
    base = render_default_config() + "# "
    pad = MAX_CONFIG_BYTES - len(base.encode("utf-8"))
    assert pad > 0
    path = tmp_path / "publisher.yaml"
    path.write_bytes((base + "a" * pad).encode("utf-8"))
    assert path.stat().st_size == MAX_CONFIG_BYTES
    config = load_config(path)
    assert config.to_dict() == {"schema": CONFIG_SCHEMA, **DEFAULTS}


def test_load_config_rejects_oversize_file(tmp_path):
    base = render_default_config() + "# "
    pad = MAX_CONFIG_BYTES - len(base.encode("utf-8")) + 1
    path = tmp_path / "publisher.yaml"
    path.write_bytes((base + "a" * pad).encode("utf-8"))
    assert path.stat().st_size == MAX_CONFIG_BYTES + 1
    with pytest.raises(ConfigError) as caught:
        load_config(path)
    assert str(MAX_CONFIG_BYTES) in str(caught.value)


def test_load_config_rejects_multibyte_file_over_byte_limit(tmp_path):
    base = render_default_config() + "# "
    char = "\u00e9"  # 2 UTF-8 bytes per character
    count = (MAX_CONFIG_BYTES - len(base.encode("utf-8"))) // 2 + 1
    text = base + char * count
    assert len(text) < MAX_CONFIG_BYTES
    assert len(text.encode("utf-8")) > MAX_CONFIG_BYTES
    path = tmp_path / "publisher.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError) as caught:
        load_config(path)
    assert str(MAX_CONFIG_BYTES) in str(caught.value)


@pytest.mark.parametrize(
    "body, duplicate_key",
    [
        (
            f"schema: {CONFIG_SCHEMA}\npublishing_enabled: false\npublishing_enabled: true\n",
            "publishing_enabled",
        ),
        (
            f"schema: {CONFIG_SCHEMA}\ndry_run: true\ndry_run: false\n",
            "dry_run",
        ),
        (
            f'schema: {CONFIG_SCHEMA}\n"publishing_enabled": false\npublishing_enabled: true\n',
            "publishing_enabled",
        ),
        (
            f"schema: {CONFIG_SCHEMA}\nnested:\n  inner: 1\n  inner: 2\n",
            "inner",
        ),
    ],
)
def test_load_config_rejects_duplicate_yaml_keys(tmp_path, body, duplicate_key):
    path = tmp_path / "publisher.yaml"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(ConfigError) as caught:
        load_config(path)
    assert duplicate_key in str(caught.value)


def _load_unique(text: str):
    loader = _UniqueKeySafeLoader(text)
    try:
        return loader.get_single_data()
    finally:
        loader.dispose()


def test_unique_key_loader_allows_merge_override_and_rejects_inline_merge_duplicate():
    merge_override = (
        "base: &base\n"
        "  publishing_enabled: false\n"
        "  dry_run: true\n"
        "child:\n"
        "  <<: *base\n"
        "  publishing_enabled: true\n"
    )
    parsed = _load_unique(merge_override)
    assert parsed["child"] == {"publishing_enabled": True, "dry_run": True}

    inline_duplicate = (
        f"schema: {CONFIG_SCHEMA}\n"
        "<<: {publishing_enabled: false, publishing_enabled: true}\n"
    )
    with pytest.raises(yaml.constructor.ConstructorError) as caught:
        _load_unique(inline_duplicate)
    assert "publishing_enabled" in str(caught.value)


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("true: 1\nTrue: 2\n", id="bool-case"),
        pytest.param("yes: 1\ntrue: 2\n", id="bool-yes-true"),
        pytest.param("no: 1\nfalse: 2\n", id="bool-no-false"),
        pytest.param("true: 1\n1: 2\n", id="bool-int-collision"),
        pytest.param("1: 1\n1.0: 2\n", id="int-float-collision"),
        pytest.param("010: 1\n8: 2\n", id="octal-decimal"),
        pytest.param("0x10: 1\n16: 2\n", id="hex-decimal"),
        pytest.param("1_000: 1\n1000: 2\n", id="underscored-int"),
        pytest.param("null: 1\n~: 2\n", id="null-tilde"),
        pytest.param('=: 1\n"=": 2\n', id="value-tag-str"),
        pytest.param(".nan: 1\n.NaN: 2\n", id="nan-variants"),
        pytest.param(
            "2001-12-14t21:59:43.10-05:00: 1\n2001-12-15T02:59:43.1Z: 2\n",
            id="equal-timestamps",
        ),
        pytest.param('!!binary "YQ==": 1\n!!binary "YQ= =": 2\n', id="binary-whitespace"),
        pytest.param("!!set {true, True}\n", id="set-bool-variant"),
        pytest.param("!!set {a, a}\n", id="set-duplicate"),
        pytest.param(
            "a: &a {x: 1}\nb: &b {y: 2}\nc:\n  <<: *a\n  <<: *b\n",
            id="duplicate-merge-key",
        ),
        pytest.param("<<: {true: 1, True: 2}\n", id="inline-merge-variant"),
        pytest.param(
            "base: &base {x: 1}\nchild:\n  <<: [*base, {true: 1, True: 2}]\n",
            id="merge-list-variant",
        ),
    ],
)
def test_unique_key_loader_rejects_canonicalized_duplicate_keys(body):
    with pytest.raises(yaml.constructor.ConstructorError, match="duplicate key"):
        _load_unique(body)


def test_load_config_rejects_canonicalized_duplicate_key_variant(tmp_path):
    path = tmp_path / "publisher.yaml"
    path.write_text(f"schema: {CONFIG_SCHEMA}\ntrue: 1\nTrue: 2\n", encoding="utf-8")
    with pytest.raises(ConfigError) as caught:
        load_config(path)
    message = str(caught.value)
    assert "not valid YAML" in message
    assert "duplicate key" in message


def test_unique_key_loader_keeps_distinct_types_and_valid_sets():
    assert _load_unique('1: a\n"1": b\n') == {1: "a", "1": "b"}
    assert _load_unique('true: a\n"true": b\n') == {True: "a", "true": "b"}
    assert _load_unique("!!set {a, b}\n") == {"a", "b"}


def test_unique_key_loader_handles_chained_and_self_referential_merges():
    chained = (
        "root: &root\n"
        "  dry_run: true\n"
        "base: &base\n"
        "  <<: *root\n"
        "  dry_run: false\n"
        "child1:\n"
        "  <<: *base\n"
        "child2:\n"
        "  <<: *base\n"
    )
    parsed = _load_unique(chained)
    assert parsed["base"]["dry_run"] is False
    assert parsed["child1"]["dry_run"] is False
    assert parsed["child2"]["dry_run"] is False

    assert _load_unique("a: &a {<<: *a, b: 1}\n") == {"a": {"b": 1}}


def test_unique_key_loader_does_not_mutate_global_safe_loader():
    with pytest.raises(yaml.constructor.ConstructorError, match="duplicate key"):
        _load_unique("a: 1\na: 2\n")
    assert yaml.safe_load("a: 1\na: 2\n") == {"a": 2}


def test_load_config_rejects_live_and_dangling_symlinks(tmp_path):
    if not hasattr(os, "O_NOFOLLOW"):
        pytest.skip("O_NOFOLLOW is not available on this platform")
    target = tmp_path / "real.yaml"
    target.write_text(render_default_config(), encoding="utf-8")
    live_link = tmp_path / "live.yaml"
    live_link.symlink_to(target)
    with pytest.raises(ConfigError) as live_caught:
        load_config(live_link)
    assert "symbolic link" in str(live_caught.value)
    assert "howlwriter linkedin init" not in str(live_caught.value)

    dangling_link = tmp_path / "dangling.yaml"
    dangling_link.symlink_to(tmp_path / "missing.yaml")
    with pytest.raises(ConfigError) as dangling_caught:
        load_config(dangling_link)
    assert "symbolic link" in str(dangling_caught.value)
    assert "howlwriter linkedin init" not in str(dangling_caught.value)


def test_load_config_rejects_directory(tmp_path):
    directory = tmp_path / "publisher.yaml"
    directory.mkdir()
    with pytest.raises(ConfigError) as caught:
        load_config(directory)
    assert "regular file" in str(caught.value)


def test_load_config_rejects_fifo_without_blocking(tmp_path):
    if not hasattr(os, "mkfifo"):
        pytest.skip("os.mkfifo is not available on this platform")
    fifo = tmp_path / "publisher.yaml"
    os.mkfifo(fifo)
    outcome: list[BaseException | None] = [None]

    def runner() -> None:
        try:
            load_config(fifo)
        except BaseException as exc:  # pragma: no cover - asserted below
            outcome[0] = exc

    worker = threading.Thread(target=runner, daemon=True)
    worker.start()
    worker.join(timeout=5)
    assert not worker.is_alive(), "load_config blocked on a FIFO"
    assert isinstance(outcome[0], ConfigError)
    assert "regular file" in str(outcome[0])


def test_load_config_rejects_invalid_utf8(tmp_path):
    path = tmp_path / "publisher.yaml"
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(ConfigError) as caught:
        load_config(path)
    assert "UTF-8" in str(caught.value)


@pytest.mark.parametrize(
    "content",
    [
        "schema: [unclosed\n",
        f"schema: {CONFIG_SCHEMA}\x00\n",
        f"schema: {CONFIG_SCHEMA}\ntimezone: 2026-99-99\n",
        f"schema: {CONFIG_SCHEMA}\npublishing_enabled: !!bool x\n",
        f"schema: {CONFIG_SCHEMA}\ntimezone: !!timestamp x\n",
    ],
)
def test_load_config_rejects_malformed_yaml(tmp_path, content):
    path = tmp_path / "publisher.yaml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigError) as caught:
        load_config(path)
    assert "not valid YAML" in str(caught.value)


def test_load_config_rejects_recursion_error_and_disposes_loader(tmp_path, monkeypatch):
    path = tmp_path / "publisher.yaml"
    path.write_text(render_default_config(), encoding="utf-8")
    disposed: list[bool] = []
    real_dispose = _UniqueKeySafeLoader.dispose

    def fake_get_single_data(self):
        raise RecursionError("maximum recursion depth exceeded")

    def tracked_dispose(self):
        disposed.append(True)
        return real_dispose(self)

    monkeypatch.setattr(_UniqueKeySafeLoader, "get_single_data", fake_get_single_data)
    monkeypatch.setattr(_UniqueKeySafeLoader, "dispose", tracked_dispose)
    with pytest.raises(ConfigError) as caught:
        load_config(path)
    assert "deeply" in str(caught.value)
    assert disposed == [True]


def test_load_config_wraps_os_error(tmp_path, monkeypatch):
    path = tmp_path / "publisher.yaml"
    path.write_text(render_default_config(), encoding="utf-8")
    real_open = os.open

    def fake_open(target, flags, *args, **kwargs):
        if os.fspath(target) == os.fspath(path):
            raise PermissionError(errno.EACCES, "Permission denied", os.fspath(target))
        return real_open(target, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", fake_open)
    with pytest.raises(ConfigError) as caught:
        load_config(path)
    assert "cannot be read" in str(caught.value)
    assert "Permission denied" in str(caught.value)


def test_load_config_closes_file_descriptor_on_success_and_rejection(tmp_path, monkeypatch):
    valid = tmp_path / "valid.yaml"
    valid.write_text(render_default_config(), encoding="utf-8")
    oversize = tmp_path / "oversize.yaml"
    oversize.write_bytes(b"a" * (MAX_CONFIG_BYTES + 1))
    directory = tmp_path / "dir.yaml"
    directory.mkdir()

    tracked_paths = {os.fspath(valid), os.fspath(oversize), os.fspath(directory)}
    active_fds: set[int] = set()
    open_count = 0
    close_count = 0
    real_open = os.open
    real_close = os.close

    def tracked_open(target, flags, *args, **kwargs):
        nonlocal open_count
        fd = real_open(target, flags, *args, **kwargs)
        if os.fspath(target) in tracked_paths:
            active_fds.add(fd)
            open_count += 1
        return fd

    def tracked_close(fd):
        nonlocal close_count
        if fd in active_fds:
            active_fds.remove(fd)
            close_count += 1
        return real_close(fd)

    monkeypatch.setattr(os, "open", tracked_open)
    monkeypatch.setattr(os, "close", tracked_close)

    load_config(valid)
    assert open_count == 1 and close_count == 1 and not active_fds

    with pytest.raises(ConfigError):
        load_config(oversize)
    assert open_count == 2 and close_count == 2 and not active_fds

    with pytest.raises(ConfigError):
        load_config(directory)
    assert open_count == 3 and close_count == 3 and not active_fds


def test_load_config_closes_file_descriptor_on_mid_read_os_error(tmp_path, monkeypatch):
    path = tmp_path / "publisher.yaml"
    path.write_text(render_default_config(), encoding="utf-8")
    target_path = os.fspath(path)
    active_fds: set[int] = set()
    read_calls = 0
    close_count = 0
    real_open = os.open
    real_read = os.read
    real_close = os.close

    def tracked_open(target, flags, *args, **kwargs):
        fd = real_open(target, flags, *args, **kwargs)
        if os.fspath(target) == target_path:
            active_fds.add(fd)
        return fd

    def faulty_read(fd, size):
        nonlocal read_calls
        if fd in active_fds:
            read_calls += 1
            if read_calls == 1:
                return real_read(fd, min(size, 8))
            raise OSError(errno.EIO, "Input/output error")
        return real_read(fd, size)

    def tracked_close(fd):
        nonlocal close_count
        if fd in active_fds:
            active_fds.remove(fd)
            close_count += 1
        return real_close(fd)

    monkeypatch.setattr(os, "open", tracked_open)
    monkeypatch.setattr(os, "read", faulty_read)
    monkeypatch.setattr(os, "close", tracked_close)

    with pytest.raises(ConfigError) as caught:
        load_config(path)
    message = str(caught.value)
    assert "cannot be read" in message
    assert "Input/output error" in message
    assert read_calls == 2
    assert close_count == 1 and not active_fds


def test_load_config_missing_file_preserves_init_hint(tmp_path):
    missing = tmp_path / "publisher.yaml"
    with pytest.raises(ConfigError) as caught:
        load_config(missing)
    assert "howlwriter linkedin init" in str(caught.value)
