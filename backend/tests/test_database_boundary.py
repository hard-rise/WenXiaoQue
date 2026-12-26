import pytest
from django.core.exceptions import ImproperlyConfigured


@pytest.mark.parametrize("name", ["", "  ", "News", "news", "NEWS ", " news "])
def test_reject_ambiguous_database_names(name):
    from config.settings import check_database_names

    with pytest.raises(ImproperlyConfigured, match="TEST_DB_NAME"):
        check_database_names("News", name)


def test_accept_separate_database_names():
    from config.settings import check_database_names

    check_database_names("news", "news_ci")
