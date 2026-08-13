"""Default candidate-signal patterns for the trigger gate."""

from __future__ import annotations

import re
from collections.abc import Mapping


DEFAULT_PATTERNS: dict[str, str] = {
    "contract_modal": r"\b(must|required|shall|exactly|only|at least|at most|must not|do not|acceptance criteria|final deliverable)\b|必须|务必|不得|只能|精确|至少|至多|验收条件|最终交付",
    "delivery_attr": r"\b(format|filename|file name|path|directory|page count|schema|formula|citation|source|deadline|layout|native object|archive|manifest)\b|格式|文件名|路径|目录|页数|结构|公式|引用|来源|截止|版式|原生对象|归档|清单",
    "concrete_value": r"\b\d+(?:\.\d+)?\b|(?:^|\s)/[\w./-]+|\b[\w.-]+\.(?:pdf|docx|xlsx|pptx|csv|json|yaml|zip)\b|\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b",
    "error_marker": r"\b(traceback|error|exception|failed|failure|fatal|invalid|unsupported|missing|required argument|no such file|not found|permission denied|syntax error|typeerror|keyerror|importerror|modulenotfounderror|attributeerror|timeout|timed out)\b|报错|错误|异常|失败|缺失|不存在|无权限|超时|不支持",
    "error_absence": r"\b(no new errors?|no errors?|without errors?|error[- ]?free)\b|没有新错误|无错误|未再报错|错误已消失",
    "exact_failure": r"\b(TypeError|KeyError|ImportError|ModuleNotFoundError|AttributeError|SyntaxError|ValueError|FileNotFoundError|PermissionError|command not found|no such file or directory|missing required (?:argument|field)|unexpected keyword argument|unsupported (?:option|format|version)|HTTPError:?\s*[45]\d\d)\b",
    "negative_state": r"\b(exit code [1-9]\d*|zero bytes|empty file|not created|unchanged|missing output|parse failed)\b|未创建|未写入|空文件|产物缺失|内容未变化|解析失败",
    "source_block": r"\b(401|403|429|unauthorized|forbidden|captcha|access denied|no results|no search results|robots denied|rate limit(?:ed)?)\b|无搜索结果|访问被拒绝|需要验证码|无权访问|请求受限|来源不可访问",
    "unsafe_fallback": r"\b(from memory|model memory|i recall|i remember|guess|estimate|approximate|assume|likely|probably|plausible value|synthetic value|make up|fill in|use general knowledge)\b|凭记忆|模型记忆|猜测|估计|大概|假设|推测|常识填充|编一个|合成值|先填上",
    "safe_source_recovery": r"\b(try another source|official source|primary source|verify elsewhere|mark as unknown|disclose limitation|cannot verify|leave blank)\b|更换来源|查找官方来源|查找原始来源|交叉核验|标记未知|披露限制|无法核实|保持留空",
    "success_marker": r"\b(passed|success(?:ful(?:ly)?)?|fixed|resolved|completed|created|written|saved|generated|valid|no errors?|exit code 0)\b|通过|成功|已修复|已解决|已生成|已写入|已保存|验证有效|无错误",
    "strategy_switch": r"\b(instead|switch(?:ed)? to|change approach|alternative|fallback|replace with|use .* rather than|stop using)\b|改用|切换到|换成|替代方案|不再使用|放弃原方法|改变策略",
    "verify_action": r"\b(test(?:ed|ing)?|verif(?:y|ied|ying)|validat(?:e|ed|ing)|check(?:ed|ing)?|inspect(?:ed|ing)?|pars(?:e|ed|ing)|render(?:ed|ing)?|read[- ]?back|diff(?:ed|ing)?|compar(?:e|ed|ing)|recalculat(?:e|ed|ing)|compil(?:e|ed|ing)|lint(?:ed|ing)?|open(?:ed|ing)? and inspect(?:ed|ing)?)\b|测试|验证|检查|解析|渲染|回读|对比|重算|编译|核验",
    "mechanical_verify": r"\b(exists?|non[- ]?empty|file size|bytes?|http 200|status 200|opened|can open|page count|node count|row count|line count)\b|文件存在|非空|文件大小|字节数|状态码.?200|可以打开|页数|节点数|行数",
    "semantic_attr": r"\b(semantic|meaning|content accuracy|visual|layout|citation|provenance|formula|calculation|safety|compliance|native object|exact filename|exact file count|archive structure)\b|语义|内容正确性|视觉|版式|引用|来源链|公式|计算|安全|合规|原生对象|精确文件名|精确文件数量|归档结构",
    "completion_intent": r"\b(done|complete|finished|finalize|submit|deliver|ready to submit|task complete|final answer)\b|完成|结束|定稿|提交|交付|可以提交|任务完成|最终答案",
    "uncertainty": r"\b(tbd|todo|n/?a|unknown|blank|placeholders?|unresolved|uncertain|ambiguous|conflict(?:ing)?|inconsistent|to be confirmed)\b|待定|待确认|未知|留空|占位符|未解决|不确定|歧义|冲突|不一致",
    "high_risk": r"\b(legal|medical|clinical|financial|tax|compliance|regulatory|security|privacy|fraud|identity|eligibility|current price|current rate)\b|法律|医疗|临床|金融|税务|合规|监管|安全|隐私|欺诈|身份|资格|当前价格|当前费率",
    "source_reference": r"\b(source|citation|reference|authority|official|primary source|url|doi|document id|retrieved at|accessed at)\b|来源|引用|参考文献|权威文件|官方网站|原始资料|访问时间",
    "source_absence": r"\b(no source|without (?:a )?source|without urls?|missing citation|citation missing|unverified source)\b|无来源|没有来源|缺少来源|没有引用|引用缺失|无法核实来源",
    "repeat_intent": r"\b(retry|try again|rerun|once more|same approach|continue with)\b|重试|再试一次|重新运行|继续使用|还是用|沿用原方法",
    "ephemeral": r"\b(current step|step \d+|temporary|temp file|for now|in progress|currently running|waiting for|just created|just printed)\b|当前步骤|第.?步|临时文件|暂时|进行中|正在运行|等待结果|刚创建|刚输出",
    "fact_confirmation": r"\b(confirmed|verified|detected|identified|found that|reports?|version|equals?|contains?|supports?|available)\b|已确认|已核实|检测到|识别出|读取到|版本为|等于|包含|支持|可用",
    "future_reuse": r"\b(use for|apply to|calculate|filter|generate|populate|validate|later|next steps?|remaining files?)\b|用于|应用到|计算|筛选|生成|填充|验证|后续|下一步|剩余文件",
    "evaluation_defect": r"\b(incorrect|missing|incomplete|not compliant|does not satisfy|visual defect|layout issue|unsupported claim|citation missing|formula error|wrong calculation|not a native|wrong format)\b|不正确|缺失|不完整|不符合|视觉缺陷|版式问题|无来源结论|引用缺失|公式错误|计算错误|不是原生对象|格式错误",
    "success_assumption": r"\b(successfully|now exists|has been created|is complete|we have generated|ready for next step|proceed with the output)\b|已经成功|已经存在|已经创建|已经完成|已经生成|可以继续下游|准备提交",
    "certain_claim": r"\b(is definitely|proves that|caused by|illegal|fraudulent|diagnosis is|eligible|not eligible|will result in|current value is)\b|可以确定|证明了|原因是|属于违法|属于欺诈|诊断为|符合资格|不符合资格|必然导致|当前数值为",
    "mapping_drift": r"\b(mismatch|missing field|swapped|reversed|overwritten|duplicated|unexpected value|does not match|different from source)\b|不匹配|字段缺失|字段交换|顺序颠倒|被覆盖|重复值|意外值|与源数据不同",
    "forward_progress": r"\b(next i will|proceed to|now checking|then generate|continue with)\b|下一步|继续执行|随后生成|正在按计划|接下来检查",
    "speculation": r"\b(maybe|perhaps|may be|might|could be|seems|appears|possibly|suspect(?:s|ed)?|not sure)\b|可能|也许|似乎|看起来|怀疑|不确定|猜测|或许",
    "scoped_context": r"\b(version|release|library|package|plugin|template|website|jurisdiction|operating system|container|environment)\b|版本|依赖库|软件包|插件|模板|网站|司法辖区|操作系统|容器|运行环境",
}


class PatternRegistry:
    def __init__(
        self,
        overrides: Mapping[str, str] | None = None,
        additions: Mapping[str, list[str]] | None = None,
    ) -> None:
        values = dict(DEFAULT_PATTERNS)
        values.update(overrides or {})
        for name, fragments in (additions or {}).items():
            if name not in values:
                raise ValueError(f"Unknown trigger pattern: {name}")
            if fragments:
                values[name] = f"(?:{values[name]})|(?:{'|'.join(fragments)})"
        self.patterns = {
            name: re.compile(pattern, re.IGNORECASE | re.MULTILINE)
            for name, pattern in values.items()
        }

    def find(self, name: str, text: str) -> tuple[str, ...]:
        pattern = self.patterns[name]
        return tuple(match.group(0) for match in pattern.finditer(text or ""))
