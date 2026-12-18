"""RAG 检索评测：bigram-IDF 基线 vs 向量+BM25 混合检索。

用法：python scripts/eval_rag.py
"""

import json
import math
import sys
import time
from collections import Counter
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENT_DIR))

from app.rag import _load_chunks, _tokenize, search_knowledge  # noqa: E402

# (问题, 期望命中的小节标题关键词)
CASES = [
    ("系安全带有什么用", ["系安全带"]),
    ("儿童安全座椅要坐到几岁", ["安全座椅"]),
    ("痛风的人尿酸要控制到多少", ["痛风石"]),
    ("糖尿病前期怎么避免变成糖尿病", ["糖尿病前期"]),
    ("不缺维生素D要不要补", ["不缺维生素 D"]),
    ("租房押金被房东扣了怎么办", ["押金"]),
    ("被裁员补偿怎么算", ["被裁先算清 N"]),
    ("心慌心跳乱要做什么检查", ["心电图"]),
    ("高血压要不要一直吃药", ["高血压"]),
    ("发烧到什么程度要去医院", ["发烧"]),
    ("食品过了保质期还能吃吗", ["保质期"]),
    ("闻到燃气味先做什么", ["燃气"]),
    ("厨房应该备哪些消防装备", ["消防三件套"]),
    ("被狗咬伤要打什么针", ["狂犬"]),
    ("手机丢了第一步做什么", ["手机丢"]),
    ("身份证丢了怎么办", ["身份证"]),
    ("信用卡和网贷还不上怎么办", ["还不上"]),
    ("买房定金能退吗", ["定金"]),
    ("加班费怎么算", ["加班费"]),
    ("试用期被辞退有补偿吗", ["试用期"]),
    ("离婚财产怎么分", ["离婚"]),
    ("彩礼能退吗", ["彩礼"]),
    ("体检套餐怎么选", ["体检"]),
    ("保健品要不要买", ["保健品"]),
    ("熬夜有什么危害", ["熬夜"]),
    ("久坐怎么缓解", ["久坐"]),
    ("喝酒多少算过量", ["喝酒"]),
    ("抽烟怎么戒", ["戒烟"]),
    ("食用油怎么选", ["食用油"]),
    ("紧急联系人应该填谁", ["紧急联系人"]),
    ("骑电动车要戴什么", ["头盔"]),
    ("家里要不要装烟雾报警器", ["烟雾报警器"]),
    ("野生蘑菇能不能吃", ["野生蘑菇"]),
    ("电动自行车能在家里充电吗", ["电动自行车"]),
    ("家里有小孩窗户要装什么", ["限位器"]),
    ("老人怎么预防跌倒", ["平衡"]),
    ("乙肝疫苗要不要补打", ["乙肝"]),
    ("被铁钉扎了要打什么针", ["破伤风"]),
    ("HPV 疫苗什么时候打最好", ["HPV"]),
    ("乳腺癌筛查多久做一次", ["乳腺癌"]),
    ("宫颈癌筛查先做什么", ["宫颈癌"]),
    ("肠癌筛查从多少岁开始", ["结直肠癌"]),
    ("流感疫苗每年都要打吗", ["流感疫苗"]),
    ("带状疱疹疫苗几岁打", ["带状疱疹"]),
    ("幽门螺杆菌阳性怎么办", ["幽门螺杆菌"]),
    ("重度吸烟者做什么检查", ["低剂量"]),
    ("心情抑郁打什么电话", ["12356"]),
    ("尿里有血要不要去医院", ["肉眼"]),
    ("骨密度检查什么时候做", ["骨密度"]),
    ("冰面多厚才能上去", ["冰面"]),
    ("角磨机怎么用才安全", ["角磨机"]),
    ("丙肝能治好吗", ["丙肝"]),
    ("下地窖前要做什么", ["有限空间"]),
    ("胃癌筛查做什么检查", ["胃镜"]),
    ("泡发的木耳能过夜吗", ["木耳"]),
    ("戒烟吃什么药", ["伐尼克兰"]),
    ("盐换成低钠盐有用吗", ["低钠盐"]),
    ("每天走多少步合适", ["7000"]),
    ("血脂多久查一次", ["血脂"]),
    ("每天睡多久合适", ["每晚睡"]),
]


def build_expected(chunks: list[dict]) -> dict[str, set[str]]:
    """按小节标题关键词找期望 chunk；找不到就回退到正文。"""
    result = {}
    for question, keywords in CASES:
        matched = set()
        for chunk in chunks:
            haystack = chunk["chapter_title"] + " " + chunk["section_title"]
            if all(keyword in haystack for keyword in keywords):
                matched.add(chunk["id"])
        if not matched:
            for chunk in chunks:
                if all(keyword in chunk["text"] for keyword in keywords):
                    matched.add(chunk["id"])
        result[question] = matched
        if not matched:
            print(f"[warn] 没有找到期望 chunk: {question} {keywords}")
    return result


def build_baseline(chunks: list[dict]):
    tokens = [
        _tokenize(chunk["chapter_title"] + " " + chunk["section_title"] + " " + chunk["text"])
        for chunk in chunks
    ]
    doc_freq = Counter()
    for item in tokens:
        doc_freq.update(set(item))
    total = len(tokens)
    idf = {
        term: math.log(1 + (total - freq + 0.5) / (freq + 0.5))
        for term, freq in doc_freq.items()
    }
    doc_sets = [set(item) for item in tokens]

    def search(query: str, top_k: int = 5) -> list[str]:
        query_terms = set(_tokenize(query))
        denominator = sum(idf.get(term, 0.0) for term in query_terms) or 1.0
        scored = []
        for index, terms in enumerate(doc_sets):
            overlap = query_terms & terms
            score = sum(idf.get(term, 0.0) for term in overlap) / denominator
            scored.append((score, index))
        scored.sort(reverse=True)
        return [chunks[index]["id"] for _, index in scored[:top_k]]

    return search


def mrr(ranks: list[int | None]) -> float:
    values = [1.0 / rank if rank else 0.0 for rank in ranks]
    return sum(values) / len(values) if values else 0.0


def main():
    chunks = _load_chunks()
    expected = build_expected(chunks)
    baseline = build_baseline(chunks)

    baseline_ranks = []
    hybrid_ranks = []
    hybrid_latency = []
    details = []

    print(f"{'问题':<24} {'基线':>6} {'混合':>6}")
    print("-" * 48)

    for question, _ in CASES:
        target = expected[question]
        if not target:
            continue

        base_ids = baseline(question, top_k=5)
        base_rank = next((i + 1 for i, doc_id in enumerate(base_ids) if doc_id in target), None)

        started = time.time()
        hybrid_results = search_knowledge(question, top_k=5)
        hybrid_latency.append((time.time() - started) * 1000)
        hybrid_ids = [item["id"] for item in hybrid_results]
        hybrid_rank = next((i + 1 for i, doc_id in enumerate(hybrid_ids) if doc_id in target), None)

        baseline_ranks.append(base_rank)
        hybrid_ranks.append(hybrid_rank)
        details.append(
            {
                "question": question,
                "baseline_rank": base_rank,
                "hybrid_rank": hybrid_rank,
                "latency_ms": round(hybrid_latency[-1]),
            }
        )
        print(f"{question:<24} {str(base_rank or '-'):>6} {str(hybrid_rank or '-'):>6}")

    count = len(baseline_ranks)
    if not count:
        print("没有有效用例")
        return

    def hit(ranks, k):
        return sum(1 for rank in ranks if rank and rank <= k) / count

    print("\n结果")
    print(f"用例数         : {count}")
    print(f"基线 Hit@1     : {hit(baseline_ranks, 1):.0%}")
    print(f"基线 Hit@5     : {hit(baseline_ranks, 5):.0%}")
    print(f"基线 MRR       : {mrr(baseline_ranks):.3f}")
    print(f"混合 Hit@1     : {hit(hybrid_ranks, 1):.0%}")
    print(f"混合 Hit@5     : {hit(hybrid_ranks, 5):.0%}")
    print(f"混合 MRR       : {mrr(hybrid_ranks):.3f}")
    print(f"混合平均延迟   : {sum(hybrid_latency) / len(hybrid_latency):.0f} ms")

    report = {
        "cases": count,
        "baseline": {
            "hit1": round(hit(baseline_ranks, 1), 3),
            "hit5": round(hit(baseline_ranks, 5), 3),
            "mrr": round(mrr(baseline_ranks), 3),
        },
        "hybrid": {
            "hit1": round(hit(hybrid_ranks, 1), 3),
            "hit5": round(hit(hybrid_ranks, 5), 3),
            "mrr": round(mrr(hybrid_ranks), 3),
            "avg_latency_ms": round(sum(hybrid_latency) / len(hybrid_latency)),
        },
        "details": details,
    }
    report_path = "data/eval_rag_report.json"
    with open(report_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print("report:", report_path)


if __name__ == "__main__":
    main()
