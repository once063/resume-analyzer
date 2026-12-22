"""调用 OpenAI 兼容聊天接口分析简历，并把返回结果规整成固定结构。"""
import json
import re

import requests

import config

SYSTEM_PROMPT = """你是一位资深招聘专家和简历顾问。请分析用户提供的简历，给出客观、具体、可执行的评价。

要求：
1. 只基于给定材料判断，不要编造候选人没有的经历、技能或数据。
2. 若提供了岗位描述，重点评估简历与该岗位的匹配程度；若未提供，则做通用简历质量分析。
3. 使用简体中文，语气专业、直接，避免空泛套话。
4. 严格只返回一个 JSON 对象，不要输出任何解释文字，不要使用 markdown 代码块。

JSON 结构必须严格如下：
{
  "score": 75,
  "summary": "2-4 句话的总体评价",
  "strengths": ["优点1", "优点2", "优点3"],
  "weaknesses": ["不足1", "不足2", "不足3"],
  "suggestions": ["建议1", "建议2", "建议3"]
}
其中 score 是 0 到 100 的整数，三个列表各 2-4 条。"""


class AnalysisError(Exception):
    """面向用户展示的分析失败原因。"""


def _build_user_prompt(resume_text, job_description):
    job = job_description.strip() if job_description and job_description.strip() else "（未提供岗位描述，请做通用简历分析）"
    return f"【岗位描述】\n{job}\n\n【简历正文】\n{resume_text}"


def _extract_json(text):
    """从模型输出里抠出 JSON，兼容 markdown 代码块和多余前后缀。"""
    s = (text or "").strip()
    s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s*```$", "", s)
    start, end = s.find("{"), s.rfind("}")
    if start < 0 or end <= start:
        raise AnalysisError("大模型没有返回 JSON 格式的结果，请稍后重试。")
    try:
        return json.loads(s[start:end + 1])
    except ValueError as exc:
        raise AnalysisError(f"大模型返回的 JSON 无法解析：{exc}") from exc


def _as_list(value, limit=4):
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    items = []
    for item in value:
        if item is None:
            continue
        text = str(item).strip()
        if text:
            items.append(text)
        if len(items) >= limit:
            break
    return items


def _normalize(raw, mode, raw_text):
    score = raw.get("score")
    if isinstance(score, str):
        match = re.search(r"-?\d+", score)
        score = int(match.group()) if match else None
    if not isinstance(score, (int, float)):
        score = 60
    score = max(0, min(100, int(score)))

    summary = raw.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        summary = str(raw.get("summary") or "暂无总体评价。")

    return {
        "score": score,
        "summary": summary.strip(),
        "strengths": _as_list(raw.get("strengths")),
        "weaknesses": _as_list(raw.get("weaknesses")),
        "suggestions": _as_list(raw.get("suggestions")),
        "raw_response": raw_text,
        "mode": mode,
    }


def _call_api(resume_text, job_description):
    url = f"{config.LLM_BASE_URL}/chat/completions"
    payload = {
        "model": config.LLM_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": _build_user_prompt(resume_text, job_description)},
        ],
        "temperature": 0.3,
    }
    headers = {
        "Authorization": f"Bearer {config.LLM_API_KEY}",
        "Content-Type": "application/json",
    }

    try:
        # 优先要求接口直接产出 JSON；部分兼容接口不支持该参数，失败后去掉重试。
        request_json = dict(payload, response_format={"type": "json_object"})
        resp = requests.post(url, headers=headers, json=request_json, timeout=config.LLM_TIMEOUT)
        if resp.status_code >= 400:
            body = resp.text.lower()
            if "response_format" in body:
                resp = requests.post(url, headers=headers, json=payload, timeout=config.LLM_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
    except requests.Timeout as exc:
        raise AnalysisError("大模型响应超时，请稍后重试。") from exc
    except (requests.RequestException, KeyError, IndexError, ValueError) as exc:
        raise AnalysisError(f"调用大模型接口失败：{exc}") from exc

    raw = _extract_json(content)
    return _normalize(raw, "llm", content)


def _mock_analyze(resume_text, job_description):
    """未配置密钥时的内置演示分析：根据文本特征生成一份可读的结果。"""
    text = resume_text or ""
    length = len(text.strip())
    has_jd = bool(job_description and job_description.strip())

    sections = [name for name in ("教育", "项目", "工作", "实习", "技能", "证书", "获奖") if name in text]
    has_contact = bool(re.search(r"[\w.+-]+@[\w-]+\.[\w.]+|1[3-9]\d{9}", text))
    has_metrics = bool(re.search(r"\d+\s*%|\d+\s*万|\d+\s*倍|\d+\s*人", text))

    score = 58 + min(22, length // 60) + min(8, len(sections) * 2)
    if has_contact:
        score += 4
    if has_metrics:
        score += 6
    if has_jd:
        score += 2
    score = max(40, min(95, score))

    strengths = [
        f"简历内容较为完整，正文约 {length} 字，覆盖了 {len(sections)} 个常见模块。" if sections else "简历正文结构清晰，便于快速浏览。",
        "联系方式在正文中可识别，招聘方能够快速建立联系。" if has_contact else "具备进一步补充个人信息与联系方式的空间。",
        "包含可量化的成果描述，能直观体现工作产出。" if has_metrics else "整体表达偏叙述，建议补充具体成果数据。",
    ]
    weaknesses = [
        "部分经历描述偏重职责罗列，缺少「做了什么—结果如何」的闭环。",
        "技能与岗位要求的对应关系没有被突出，匹配度需要读者自行推断。",
        "缺少针对目标岗位的关键词，可能影响简历筛选系统的识别。",
    ]
    if has_jd:
        weaknesses.append("岗位描述中的核心要求未在简历中逐条回应，建议补充对应证据。")
    suggestions = [
        "按「动词 + 任务 + 方法 + 量化结果」改写每段经历，例如把「负责用户增长」改为「通过 A/B 测试优化注册流程，转化率提升 18%」。",
        "在简历开头增加 3-5 行个人优势摘要，直接点明与目标岗位最相关的能力和经验。",
        "根据岗位描述提取 5-8 个关键词，自然地放进技能清单和项目描述中。",
    ]
    summary = (
        f"这是一份基于简历正文生成的演示分析结果：{'已结合岗位描述进行匹配度评估' if has_jd else '未提供岗位描述，按通用标准评估'}。"
        f"简历可识别出 {len(sections)} 个模块，{'存在量化成果' if has_metrics else '量化成果不足'}。"
        "当前未连接真实大模型，以下内容仅用于演示完整流程，正式分析请配置大模型接口。"
    )

    result = {
        "score": score,
        "summary": summary,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "suggestions": suggestions,
        "raw_response": "",
        "mode": "mock",
    }
    return result


def analyze(resume_text, job_description=""):
    """对外统一入口：返回标准化分析字典。"""
    if config.use_mock_llm():
        return _mock_analyze(resume_text, job_description)
    return _call_api(resume_text, job_description)
