import io
import json
import zipfile

import pytest
from accounts.models import ActionToken
from core.models import Favorite, Subscription
from cryptography.fernet import Fernet
from django.contrib.auth.models import Group, Permission
from django.core import serializers
from django.core.management import CommandError, call_command
from django.db import connection


@pytest.mark.django_db(transaction=True)
def test_encrypted_backup_preserves_relationships_and_excludes_tokens(
    tmp_path, settings, user, issue
):
    settings.RUNTIME_ROOT = tmp_path / "runtime"
    raw = settings.RUNTIME_ROOT / "raw" / "one.xml"
    raw.parent.mkdir(parents=True)
    raw.write_text("原始资料", encoding="utf-8")
    Favorite.objects.create(user=user, item=issue.items.get())
    Subscription.objects.create(user=user, topic=issue.topic)
    group = Group.objects.create(name="Backup verification editors")
    group.permissions.add(
        Permission.objects.get(codename="view_issue", content_type__app_label="core")
    )
    user.groups.add(group)
    ActionToken.issue(user, "verify")
    backup, key = tmp_path / "backup.enc", tmp_path / "secret.key"
    call_command("backup_project", output=str(backup), key_file=str(key), stdout=io.StringIO())
    with zipfile.ZipFile(
        io.BytesIO(Fernet(key.read_bytes()).decrypt(backup.read_bytes()))
    ) as archive:
        records = json.loads(archive.read("database.json"))
        models = {r["model"] for r in records}
        assert {"accounts.user", "core.subscription", "core.favorite", "core.issueitem"} <= models
        assert not {"accounts.actiontoken", "sessions.session"} & models
        # Natural references to users resolve, and the backup keeps its Chinese bytes.
        restored = list(serializers.deserialize("json", json.dumps(records)))
        assert any(obj.object._meta.label_lower == "core.favorite" for obj in restored)
        assert archive.read("files/raw/one.xml").decode() == "原始资料"
        fixture = tmp_path / "roundtrip.json"
        fixture.write_bytes(archive.read("database.json"))
    # Only pytest's isolated MySQL database is flushed, never the project database.
    assert connection.settings_dict["NAME"] == connection.settings_dict["TEST"]["NAME"]
    call_command("flush", interactive=False, verbosity=0)
    call_command("loaddata", str(fixture), verbosity=0)
    restored_favorite = Favorite.objects.select_related("user", "item__issue").get()
    assert restored_favorite.user.email == user.email
    assert restored_favorite.item.issue.title == issue.title
    assert Subscription.objects.get().user_id == restored_favorite.user_id
    assert restored_favorite.user.groups.get().permissions.get().codename == "view_issue"
    assert ActionToken.objects.count() == 0
    with pytest.raises(CommandError, match="overwrite"):
        call_command("backup_project", output=str(backup), key_file=str(key))


@pytest.mark.django_db(transaction=True)
def test_retention_only_prunes_managed_files_and_separates_key(tmp_path, settings):
    settings.RUNTIME_ROOT = tmp_path / "runtime"
    root, key = tmp_path / "backups", tmp_path / "secrets" / "key"
    root.mkdir()
    for day in range(1, 11):
        (root / f"daily-200001{day:02d}.enc").write_bytes(b"old backup")
    keep = root / "manual-important.enc"
    keep.write_bytes(b"do not prune")
    call_command("rotate_backups", directory=str(root), key_file=str(key), stdout=io.StringIO())
    assert len(list(root.glob("daily-*.enc"))) == 7
    assert len(list(root.glob("weekly-*.enc"))) == 1
    assert keep.read_bytes() == b"do not prune"
    with pytest.raises(CommandError, match="outside"):
        call_command("rotate_backups", directory=str(root), key_file=str(root / "key"))
