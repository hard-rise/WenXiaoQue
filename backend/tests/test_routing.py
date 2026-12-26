from core.models import Topic
from core.services.ai import source_allows_topic


def test_source_topic_prevents_math_papers_filling_company_feed(article, topic):
    company = Topic.objects.create(slug="ai-industry", name="AI 公司与产品")
    assert source_allows_topic(article, topic)
    assert not source_allows_topic(article, company)
