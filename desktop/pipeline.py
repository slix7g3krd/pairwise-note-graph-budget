"""笔记双链图谱的离线构建管线。

探针口径（bench/probe.py，KIND="accuracy"）：
- 输入批次为 ``[{"values": [int, ...]}, ...]``，每条对应一个图谱节点
  及其全部入边/引用的聚合载荷。
- 输出与输入等长、同序，每条为 ``{"label": <int>}``。
- label 必须由全部 values 精确聚合得到（``sum(values) % labels``），
  不允许通过抽样、跳过元素等近似手段换取时延——对应业务约束
  “不许靠少画节点或省略连线换帧率”。

设计：
- ``process`` 是无状态纯函数，不依赖 ``prepare`` 即可独立工作，
  同输入必然同输出（确定性 / reset 隔离用例）。
- 不在模块级保留输入负载，峰值内存只取决于单次批次大小，
  重复调用不会让内存增长（memory_growth_stable 用例）。
- 标签取值范围是小整数（0..15），复用 CPython 小整数对象，
  输出阶段几乎不产生新的整数分配。
"""

# 与 bench/probe.py 的 PARAMS["labels"] 保持一致；作为模块常量，
# process 内通过局部绑定访问，避免全局查找开销。
LABEL_COUNT = 16

# 模块级预热状态：只保存统计信息，不持有任何负载引用，
# 因此不会造成跨批次的内存累积。
_state = {"prepared": 0, "seen": 0}


def prepare(items):
    """索引预热：校验批次结构并记录规模，不保留负载本身。

    允许的预热手段（分层/视野增量/索引预热）在这里体现为
    一次性的结构校验，使后续 ``process`` 走纯计算快路径。
    """
    n = 0
    for item in items:
        values = item.get("values")
        if not isinstance(values, list):
            raise ValueError("每个输入项必须包含 list 类型的 values 字段")
        n += 1
    _state["prepared"] += 1
    _state["seen"] = n
    return None


def process(batch, options=None):
    """对整批节点载荷做精确聚合并产出标签。

    - 与输入等长、同序；空批次返回 ``[]``。
    - 只读输入，不修改任何输入对象。
    - 纯函数：相同输入始终得到相同输出，与是否调用过
      ``prepare`` / ``reset`` 无关。
    """
    if not batch:
        return []

    labels = LABEL_COUNT
    _sum = sum  # 局部绑定，热路径上避免全局/内建查找
    return [
        {"label": _sum(item["values"]) % labels}
        for item in batch
    ]


def reset():
    """清空预热状态，保证跨会话隔离；不影响 process 的纯函数语义。"""
    _state["prepared"] = 0
    _state["seen"] = 0
