from __future__ import annotations

import re
from typing import Any


DOCUMENTS: list[dict[str, Any]] = [
    {
        "id": "office-card",
        "title": "学生校园卡管理办法",
        "category": "办事指南",
        "doc_number": "演示制度〔2026〕02号",
        "department": "校园卡服务中心",
        "summary": "校园卡遗失后应先挂失，再提交补办申请；补办工本费 20 元，制卡约需 3 个工作日。",
        "tags": ["校园卡", "补办", "挂失", "工本费"],
        "sections": [
            {
                "heading": "挂失与补办",
                "paragraphs": [
                    "校园卡遗失、损坏或无法读取时，应先办理挂失，再提交补办申请。挂失即时生效，挂失前发生的消费由持卡人自行承担。",
                    "补办校园卡收取工本费 20 元，领取新卡时缴纳。提交成功后会生成唯一回执，可在工单中心查看办理进度。",
                    "补办申请提交后一般 3 个工作日内完成制卡。请携带本人身份证或学生证到所选校区的校园卡服务窗口领取。",
                ],
            },
            {
                "heading": "服务窗口",
                "paragraphs": [
                    "天赐庄校区服务窗口位于敬文书院一楼，独墅湖校区位于炳麟图书馆北楼，阳澄湖校区位于行政楼 A 座 108。",
                    "办理时间以各校区窗口公告为准。线上提交申请不代表实体卡即时制发，请按预约时段前往。",
                ],
            },
        ],
    },
    {
        "id": "office-network",
        "title": "校园网络报修服务规范",
        "category": "办事指南",
        "doc_number": "演示制度〔2026〕05号",
        "department": "信息化建设与管理中心",
        "summary": "网络报修需说明校区、故障类型与具体现象；紧急故障优先响应，受理后可在工单中心追踪。",
        "tags": ["网络", "报修", "断网", "维修", "WiFi"],
        "sections": [
            {
                "heading": "报修范围",
                "paragraphs": [
                    "校园网络报修包括宿舍有线网络、无线网络、校园网账号、网络端口和路由器连接异常。",
                    "提交报修时应填写校区、故障类别和具体现象。描述越完整，维护人员越容易定位问题。",
                ],
            },
            {
                "heading": "受理与派单",
                "paragraphs": [
                    "报修单提交后会按校区自动派单。影响整层或整栋楼的网络故障按紧急工单优先处理。",
                    "维修人员可能通过预留联系方式确认现场情况。请保持联系方式可用，并在工单中补充排查结果。",
                ],
            },
        ],
    },
    {
        "id": "office-leave",
        "title": "学生请假管理规定",
        "category": "学工事务",
        "doc_number": "演示制度〔2026〕08号",
        "department": "学生工作处",
        "summary": "请假 3 天以内由辅导员审批，超过 3 天需学院二级审批；返校后应在 1 个工作日内销假。",
        "tags": ["请假", "审批", "销假", "辅导员", "学院"],
        "sections": [
            {
                "heading": "审批权限",
                "paragraphs": [
                    "请假 3 天以内（含 3 天）的申请由辅导员审批。请假超过 3 天的，辅导员审核后还需提交学院审批。",
                    "请假期间应保持通讯畅通。因病请假可根据学校要求补充医院诊断证明，因事请假应写明具体事由。",
                ],
            },
            {
                "heading": "撤回与销假",
                "paragraphs": [
                    "申请仍在审批中时，学生可以主动撤回；撤回后原申请不再继续审批，需要时可重新提交。",
                    "请假获批后，学生应在返校 1 个工作日内办理销假。逾期不销假可能按学校考勤规定处理。",
                ],
            },
        ],
    },
    {
        "id": "office-scholarship",
        "title": "本科生奖学金评定办法",
        "category": "学工事务",
        "doc_number": "演示制度〔2026〕11号",
        "department": "学生工作处",
        "summary": "奖学金申请通常需要成绩单、排名证明、个人陈述和成果材料，参评学年课程应达到评审基本条件。",
        "tags": ["奖学金", "材料", "成绩", "申请", "评奖"],
        "sections": [
            {
                "heading": "申请材料",
                "paragraphs": [
                    "申请奖学金一般需要准备个人申请表、成绩单、综合排名或班级表现证明、个人陈述以及获奖、科研或志愿服务材料。",
                    "不同奖项的材料和截止时间可能不同，应以当年评审通知和学院实施细则为准。",
                ],
            },
            {
                "heading": "评审条件",
                "paragraphs": [
                    "参评学生应遵守校纪校规，参评学年课程考核应达到奖项规定的基本条件。存在不及格课程时，是否具备参评资格以具体奖项规则为准。",
                    "材料应真实可核验。弄虚作假一经查实，学校可取消评奖资格并按规定处理。",
                ],
            },
        ],
    },
    {
        "id": "office-transfer",
        "title": "本科生转专业管理办法",
        "category": "教务事务",
        "doc_number": "演示制度〔2026〕13号",
        "department": "教务处",
        "summary": "转专业通常集中受理，需满足年级、成绩与专业接收条件，并通过转出学院资格审核和转入学院考核。",
        "tags": ["转专业", "绩点", "考核", "申请", "教务"],
        "sections": [
            {
                "heading": "申请条件",
                "paragraphs": [
                    "申请转专业的学生应处于允许申请的年级，已修课程和平均学分绩点达到学校及接收专业公布的要求。",
                    "每名学生在同一批次通常只能申请一个专业。特殊招生类型、正在休学或已有转专业经历的学生可能不适用。",
                ],
            },
            {
                "heading": "办理程序",
                "paragraphs": [
                    "学生先通过教务系统提交申请，再由转出学院审核资格。转入学院可组织笔试、面试或综合考核。",
                    "拟接收名单需经过公示和学校审批。获准后，已修课程的学分认定由转入学院按培养方案审核。",
                ],
            },
        ],
    },
    {
        "id": "office-library",
        "title": "图书馆借阅与座位使用规则",
        "category": "图书馆",
        "doc_number": "演示制度〔2026〕16号",
        "department": "图书馆",
        "summary": "本科生一般可借 10 册，借期 30 天，可续借 1 次；座位预约后应在规定时间内签到。",
        "tags": ["图书馆", "借阅", "续借", "座位", "自习室"],
        "sections": [
            {
                "heading": "借阅规则",
                "paragraphs": [
                    "本科生一般可借 10 册图书，借期为 30 天。到期前可续借 1 次，续借期限为 15 天。",
                    "图书逾期、污损或遗失应按规定处理。存在逾期未还记录时，借阅权限可能暂时受限。",
                ],
            },
            {
                "heading": "座位预约",
                "paragraphs": [
                    "图书馆自习座位采用实名预约。预约成功后应在开始时间前后规定时间内签到。",
                    "未按时签到且未取消会记录违约。累计违约达到规定次数时，预约权限可能被暂停。",
                ],
            },
        ],
    },
    {
        "id": "office-conduct",
        "title": "学生违纪处分实施细则",
        "category": "规章制度",
        "doc_number": "演示制度〔2026〕18号",
        "department": "学生工作处",
        "summary": "考试违纪、学术不端和日常违纪按情节处理；学生享有陈述、申辩和申诉权利。",
        "tags": ["处分", "违纪", "考试", "申诉", "学术不端"],
        "sections": [
            {
                "heading": "处分与程序",
                "paragraphs": [
                    "学校对违纪学生坚持教育与惩戒相结合。处分前应告知拟处分的事实、理由和依据，并听取学生陈述和申辩。",
                    "学生对处分决定不服的，可以按决定书载明的期限和渠道提出申诉。申诉期间是否暂缓执行由学校依规决定。",
                ],
            },
            {
                "heading": "考试与学术规范",
                "paragraphs": [
                    "考试违纪、作弊以及抄袭、剽窃、伪造数据等学术不端行为，根据情节和学校规定给予相应处理。",
                    "学生应保留能够证明事实和程序的相关材料，并通过正式申诉渠道提出诉求。",
                ],
            },
        ],
    },
    {
        "id": "office-community",
        "title": "失物招领与意见反馈管理办法",
        "category": "校园服务",
        "doc_number": "演示制度〔2026〕21号",
        "department": "学生服务大厅",
        "summary": "失物招领应写明校区、地点、物品特征和联系方式；意见反馈可匿名提交。",
        "tags": ["失物招领", "寻物", "招领", "反馈", "匿名"],
        "sections": [
            {
                "heading": "失物招领",
                "paragraphs": [
                    "发布寻物或招领信息时，应选择校区并填写物品标题、类别、地点和可辨识特征。",
                    "涉及证件、银行卡等敏感物品时，建议只留下必要联系方式，不公开完整证件号码。",
                ],
            },
            {
                "heading": "意见反馈",
                "paragraphs": [
                    "师生可对教学、后勤、校园设施和学生服务提出意见。提交时可选择匿名。",
                    "反馈内容应具体、可核实。涉及人身安全或紧急事件时，应直接联系校园应急和安全部门。",
                ],
            },
        ],
    },
]


def _terms(text: str) -> set[str]:
    lowered = text.lower()
    terms = set(re.findall(r"[a-z0-9_]+", lowered))
    for run in re.findall(r"[\u4e00-\u9fff]+", lowered):
        if len(run) == 1:
            terms.add(run)
            continue
        terms.update(run[index : index + 2] for index in range(len(run) - 1))
    return terms


def list_documents() -> list[dict[str, Any]]:
    return [
        {
            "id": item["id"],
            "title": item["title"],
            "category": item["category"],
            "doc_number": item["doc_number"],
            "department": item["department"],
            "summary": item["summary"],
            "tags": item["tags"],
            "section_count": len(item["sections"]),
        }
        for item in DOCUMENTS
    ]


def get_document(doc_id: str) -> dict[str, Any] | None:
    return next((item for item in DOCUMENTS if item["id"] == doc_id), None)


def categories() -> dict[str, int]:
    result: dict[str, int] = {}
    for item in DOCUMENTS:
        result[item["category"]] = result.get(item["category"], 0) + 1
    return result


def search(query: str, limit: int = 6) -> list[dict[str, Any]]:
    query_terms = _terms(query)
    if not query_terms:
        return []
    results: list[dict[str, Any]] = []
    for document in DOCUMENTS:
        metadata = f"{document['title']} {document['summary']} {' '.join(document['tags'])}"
        for section in document["sections"]:
            for index, paragraph in enumerate(section["paragraphs"]):
                haystack = f"{metadata} {section['heading']} {paragraph}"
                overlap = len(query_terms & _terms(haystack))
                if overlap <= 0:
                    continue
                score = overlap / max(1, len(query_terms))
                if any(tag.lower() in query.lower() for tag in document["tags"]):
                    score += 0.22
                if document["title"] in query:
                    score += 0.35
                results.append(
                    {
                        "chunk_id": f"{document['id']}:{section['heading']}:{index}",
                        "doc_id": document["id"],
                        "doc_title": document["title"],
                        "doc_number": document["doc_number"],
                        "category": document["category"],
                        "chapter": section["heading"],
                        "content": paragraph,
                        "score": round(min(score, 1.0), 4),
                    }
                )
    results.sort(key=lambda item: item["score"], reverse=True)
    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in results:
        key = (item["doc_id"], item["chapter"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
        if len(deduped) >= limit:
            break
    return deduped
