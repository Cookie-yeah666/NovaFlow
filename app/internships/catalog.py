from __future__ import annotations

from pydantic import BaseModel, Field


class SourceDefinition(BaseModel):
    source_id: str
    display_name: str
    source_kind: str
    allowed_hosts: set[str]
    boards: list[str] = Field(default_factory=list)
    config: dict[str, str] = Field(default_factory=dict)


class CategoryDefinition(BaseModel):
    category_id: str
    label: str
    enabled: bool = False


CATEGORY_DEFINITIONS: tuple[CategoryDefinition, ...] = (
    CategoryDefinition(category_id="computer", label="\u8ba1\u7b97\u673a", enabled=True),
    CategoryDefinition(category_id="finance", label="\u91d1\u878d\u4e0e\u8d22\u4f1a"),
    CategoryDefinition(category_id="design", label="\u8bbe\u8ba1\u4e0e\u4f20\u5a92"),
    CategoryDefinition(category_id="electronics", label="\u7535\u5b50\u4fe1\u606f\u4e0e\u901a\u4fe1"),
    CategoryDefinition(category_id="mechanical", label="\u673a\u68b0\u4e0e\u5236\u9020"),
    CategoryDefinition(category_id="medicine", label="\u533b\u836f\u4e0e\u751f\u547d\u79d1\u5b66"),
    CategoryDefinition(category_id="built_environment", label="\u571f\u6728\u5efa\u7b51\u4e0e\u73af\u5883"),
)


# Board tokens and tenants are explicit. Adding a company requires a reviewed
# code/config change, never an arbitrary URL from a request.
DEFAULT_SOURCES: tuple[SourceDefinition, ...] = (
    SourceDefinition(
        source_id="greenhouse",
        display_name="Greenhouse",
        source_kind="official_api",
        allowed_hosts={"boards-api.greenhouse.io"},
        boards=["stripe", "anthropic", "figma", "reddit", "canva"],
    ),
    SourceDefinition(
        source_id="lever",
        display_name="Lever",
        source_kind="official_api",
        allowed_hosts={"api.lever.co"},
        boards=["palantir", "spotify", "shieldai"],
    ),
    SourceDefinition(
        source_id="ashby",
        display_name="Ashby",
        source_kind="official_api",
        allowed_hosts={"api.ashbyhq.com"},
        boards=["openai", "ramp", "notion"],
    ),
    SourceDefinition(
        source_id="smartrecruiters",
        display_name="SmartRecruiters",
        source_kind="official_api",
        allowed_hosts={"api.smartrecruiters.com"},
        boards=["BoschGroup", "Visa"],
    ),
    SourceDefinition(
        source_id="workday",
        display_name="Workday",
        source_kind="official_api",
        allowed_hosts={"nvidia.wd5.myworkdayjobs.com"},
        config={
            "tenant": "nvidia",
            "host": "nvidia.wd5.myworkdayjobs.com",
            "site": "NVIDIAExternalCareerSite",
        },
    ),
    SourceDefinition(
        source_id="beisen",
        display_name="北森",
        source_kind="public_web",
        allowed_hosts={"ubtrobot.zhiye.com", "mediatek.zhiye.com"},
        boards=["ubtrobot", "mediatek"],
    ),
    SourceDefinition(
        source_id="jd",
        display_name="京东招聘",
        source_kind="official_api",
        allowed_hosts={"campus.jd.com"},
        boards=["internship"],
    ),
    SourceDefinition(
        source_id="shixiseng",
        display_name="\u5b9e\u4e60\u50e7",
        source_kind="public_web",
        allowed_hosts={"www.shixiseng.com"},
        boards=["Python", "\u7b97\u6cd5", "\u5f00\u53d1"],
        config={"max_pages": "1", "max_details": "5", "delay_seconds": "0.8"},
    ),
)
