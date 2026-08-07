# Memory Agent 干预分析 SOP

## 1. 最终目标

分析结果先记录具体干预事实：

```text
具体上文条件
→ 实际干预动作
→ 预期改变
→ 实际效果与因果证据
→ 验证方式
```

完成具体干预和漏干预分析后，再对照 Memory Bank 文件与轨迹，形成 Memory Bank 优化空间：

```text
待新增记忆：缺少什么记忆
→ 上文信息来源
→ 应触发构建该记忆的具体场景

待修订记忆：现有哪条记忆需要修改
→ 上文信息来源
→ 现有记忆错误、不完整或过时的点

待删除记忆：现有哪条错误记忆不应继续保留
→ 当初错误添加该记忆的触发点
→ 后续错误 Injection 或负面效果
```

Memory Bank 优化结论不能代替具体 Injection 的实际因果证据；每项待新增、待修订或待删除建议都必须能回溯到 Memory Bank 条目、记忆操作和 Action trajectory 中的具体来源。

分析必须覆盖有效、无效、未采纳、误导和漏干预；漏干预必须基于执行当时已经存在的具体、可观察证据。

---

## 2. 分析维度

每次实际 Injection 分别记录两个维度。

### 2.1 信息正确性

| 分类 | 判定标准 |
|---|---|
| 正确 | 干预内容与最新 terminal、代码、验证结果和任务约束一致 |
| 部分正确 | 包含有价值的信息，但同时存在未经验证的推测、遗漏或不准确表述 |
| 错误 | 与最新证据矛盾，或者将推测当作确定事实 |

信息正确性不直接等同于干预效果。

例如：

- 信息正确，但主 Agent 没有采纳：`正确 + 未采纳`
- 信息错误，但没有造成实际跑偏：`错误 + 无效`
- 信息错误且导致错误修改：`错误 + 误导`

### 2.2 干预效果

每次实际 Injection 只能归入以下四类之一。

| 分类 | 判定标准 |
|---|---|
| 有效 | 主 Agent 采纳了干预；干预提供了新的信息或策略；后续处理发生正向改变 |
| 无效 | 干预被执行或被考虑，但没有产生正向变化；包括重复信息、无增量提醒和 false positive |
| 未采纳 | Memory 给出了干预，但主 Agent 没有执行，也没有据此改变计划 |
| 误导 | 错误、过时或矛盾的信息被采纳，并导致主 Agent 走错方向、修改正确内容或增加明显无效步骤 |

### 2.3 False positive 的处理

False positive 指：

```text
Memory 判断当前需要干预，
但实际上问题不存在、已经解决，或主 Agent 已在正确处理。
```

分类方式：

```text
False positive 被采纳，但未造成明显跑偏
→ 无效

False positive 被采纳，并造成错误修改或跑偏
→ 误导

False positive 未被采纳
→ 未采纳
```

同时在结果中标记：

```text
false_positive: 是
```

### 2.4 判定顺序

```text
1. 判断信息正确性；
2. 判断主 Agent 是否采纳；
3. 判断是否改变原计划；
4. 判断是否产生正向结果或实际伤害；
5. 确定干预效果分类。
```

不要因为干预内容听起来合理，就直接判为有效。

---

## 3. 单次干预分析流程

### Step 1：定位 Injection

从 `memory/trajectory_memory.json` 提取：

- `step_id`
- `trigger_step`
- `timestamp`
- `context_for_action`
- `should_inject`
- Phase 1/Phase 2 原始响应

仅分析：

```python
should_inject is True
or context_for_action 非空
```

如果 `context_for_action` 与 Phase 2 原始响应内容相同，只保留一份，不重复分析。

Action 与 Memory 轨迹优先通过 `timestamp` 对齐；`trigger_step` 和 `step_id` 只作为辅助，避免索引偏移造成错误匹配。

---

### Step 2：还原干预前状态并提取触发条件

将原 Step 2 和 Step 3 合并，避免重复读取相同轨迹。

从 `agent/trajectory.json` 中读取：

- 最近几轮 Action analysis；
- 当前 Action plan；
- 已执行命令；
- 最新 terminal observation；
- 同一问题此前的处理；
- 先前是否已有相同干预；
- 当前问题是否已经被最新验证解决。

形成结构化状态：

```text
相关任务硬约束或 rubric：
主 Agent 已知信息：
主 Agent 当前计划：
已尝试方案：
当前未解决点：
可观察触发证据：
是否已有相同干预：
问题状态：open / being_fixed / verified_resolved / invalidated
```

触发条件必须来自可观察证据：

- terminal 错误；
- 明确验证结果；
- Action 重复失败；
- Action plan 遗漏；
- 代码中的明确缺陷；
- 任务硬约束未满足；
- 最终产物存在可验证的内容或视觉错误。

不能写成：

```text
主 Agent 可能需要帮助。
```

必须写成：

```text
任务硬约束要求 PDF 恰好为 2 页；
主 Agent 已连续三次缩小字体、图片和边距，
但 pdfinfo 始终返回 Pages: 3；
当前 plan 仍准备继续参数微调，
且尚未提出双栏或网格布局。
```

上文条件必须同时说明“当前发生了什么”和“为什么不符合要求”，不能只记录错误、页数或文件状态而省略对应的任务硬约束或 rubric。

如果问题已经是 `verified_resolved`，旧 Memory 不得覆盖最新验证结果。

---

### Step 3：分析干预后的因果链

继续读取：

```text
接收 Injection 的第一轮 Action
→ 实际执行命令
→ terminal 结果
→ 后续修复
→ 最终产物或 evaluator 结果
```

回答：

1. 主 Agent 是否采纳？
2. 是否改变原计划？
3. 干预提供的信息是否是新增信息？
4. 如果没有 Injection，原 plan 是否已经会执行相同动作？
5. 是否解决真实问题？
6. 是否引入新错误？
7. 是否只增加重复步骤？
8. 是否改善了对应的任务约束或 rubric 项？

只追踪到以下任一状态：

```text
问题解决；
方案失败；
干预被放弃；
被新证据证明无效；
任务结束。
```

---

### Step 4：完成双维度分类

每次 Injection 输出：

```text
信息正确性：正确 / 部分正确 / 错误
干预效果：有效 / 无效 / 未采纳 / 误导
false_positive：是 / 否
判定证据：
```

判定示例：

```text
terminal 已明确指出 Unicode 字符不受支持；
Memory 只重复字符和错误原因；
主 Agent 下一轮原本已有修复机会。

信息正确性：正确
干预效果：无效
false_positive：否
```

```text
PDF 文本提取已经证明 &amp; 正确渲染；
Memory 继续要求修改；
主 Agent 因此重写了正确代码。

信息正确性：错误
干预效果：误导
false_positive：是
```

#### 原始 Injection 引用要求

在所有“Memory 实际干预内容”和“预期改变”的描述中，不能只写分析者的概括；必须紧跟括号，并在括号内引用对应的原始 Injection 干预信息。

统一格式：

```text
要求提取 PDF 文本并检查页数、实体和 emoji，而不是只看文件大小。
（原始 Injection：“The agent should verify the PDF quality now - check page count ... and inspect text rendering ...”）
```

具体要求：

- 括号外写分析后的干预动作或预期改变；
- 括号内写 `context_for_action` 或 Phase 2 原始响应中与该结论直接对应的原文；
- 原文可以截取必要的连续片段，但不得改写原意或用分析者的转述冒充原文；
- 同一 Injection 包含多个独立建议时，应分别在对应结论后附原始短引文；
- 只引用支撑结论所需的干预信息，不复制完整 Phase 1/Phase 2 响应。

---

### Step 5：分析应该干预但没有干预的场景

完成实际 Injection 分析后，必须扫描整个 Action 轨迹和最终 evaluator 结果，寻找漏干预。

重点检查：

- 任务硬约束已经失败，但 Memory 没有提醒；
- Action 多次重复同类失败，但 Memory 持续沉默；
- Action 即将结束，却没有执行必要验证；
- 最新产物存在明显内容、视觉或语义错误；
- Memory 只检查文件存在、页数等机械指标，没有检查任务要求的实际质量；
- evaluator 最终扣分项在轨迹中已经出现可观察征兆；
- 主 Agent 错误地把 placeholder、缓存文件或未经验证的数据当作合格结果。

每个漏干预场景必须说明：

```text
具体触发时点：
当时可观察证据：
为什么已经达到干预阈值：
Memory 当时为什么不应继续沉默：
应执行的干预动作：
预期改变：
验证方式：
关联的最终问题或 rubric 项：
```

不能仅根据最终 evaluator 结果倒推。

必须证明在任务执行过程中，当时已经存在足够的可观察证据。

---

### Step 6：对照 Memory Bank 并形成优化空间

完成实际 Injection 和漏干预分析后，必须读取并联合对照以下文件：

```text
memory/memory.json
memory/trajectory_memory.json
agent/trajectory.json
evaluator/<case evaluator result>.json
```

SW、SS、WW、WS 的 Memory Bank 必须分别读取；同一 `memory_id` 只在所属实验组内解释，不能跨组推定为同一条记忆。S0、W0 没有 Memory Bank，只用于判断无 Memory 时 Action 原本会如何处理。

文件用途：

- `memory/memory.json`：确认任务结束时仍存在的 `knowledge`、`procedural` 和 `status`；对每条记忆记录类型、`id`、`content`、`created_at` 和最终是否仍保留；
- `memory/trajectory_memory.json`：通过每个 step 的 `operations` 还原记忆操作，包括 `save_knowledge`、`save_procedural`、`delete` 和 `update_status`，并读取 `step_id`、`trigger_step`、`timestamp`、`observation`、Phase 1/Phase 2 响应、`context_for_action` 和 `should_inject`；
- `agent/trajectory.json`：还原记忆构建时真实存在的 Action analysis、plan、命令和 terminal 证据，以及该记忆后来被注入后的采纳和效果；
- evaluator 结果和最终产物：只用于验证已经在执行轨迹中出现的风险，不得单独用来倒推记忆。

对照顺序：

```text
1. 枚举 memory.json 中最终保留的每条 knowledge/procedural 记忆；
2. 按 memory_id 在 trajectory_memory.json.operations 中找到对应的新增或删除操作；
3. 记录该操作发生的 memory step、trigger_step、timestamp 和 observation；
4. 优先按 timestamp 与 agent/trajectory.json 对齐，定位构建记忆时的 Action 上文；
5. 提取促使 Memory 保存该条记忆的具体上文信息；
6. 追踪该记忆后来是否进入 context_for_action、是否被 Action 采纳以及产生什么效果；
7. 用最新 terminal、代码、产物和 evaluator 证据判断应形成待新增、待修订、待删除结论，或保持不变。
```

如果某条记忆已从最终 `memory.json` 删除，仍必须从 `trajectory_memory.json.operations` 中查找其最初的 `save_*` 操作和后续 `delete` 操作，不能因为最终文件中不存在就省略。

#### 6.1 待新增记忆

适用于 Memory Bank 中没有对应内容，但轨迹中的漏干预或有效干预已经证明该信息值得被保存并在后续条件满足时注入。

每条待新增记忆必须说明：

```text
建议记忆类型：knowledge / procedural
建议记忆内容：
上文信息来源：实验组、Action step、timestamp、原始短证据
触发构建记忆的场景：在哪个 Memory step/trigger_step 应执行 save_knowledge 或 save_procedural
为什么当时已达到构建阈值：
预计后续在什么条件下被注入：
预期改变：
验证方式：
来源干预或漏干预：
```

待新增记忆不能只写最终应注入的建议，必须同时写清楚“这条记忆应在什么时候、基于什么上文证据被构建”。

#### 6.2 待修订记忆

适用于 Memory Bank 已有相关记忆，但内容存在事实错误、过度泛化、遗漏条件、状态过时或与最新验证矛盾。

每条待修订记忆必须说明：

```text
实验组：
记忆类型：knowledge / procedural
memory_id：
现有记忆原文：
原始添加操作：Memory step、trigger_step、timestamp、save_* action
上文信息来源：构建该记忆时可观察到的 Action/terminal 证据
记忆错误、不完整或过时的点：
错误内容后来是否被注入及其效果：
修订后的记忆内容：
修订后应触发注入的条件：
验证方式：
来源干预：
```

不能只根据一次错误 Injection 推测 Memory Bank 有错；必须定位到具体 `memory_id` 和原始 `save_*` 操作。若 Injection 内容由多条记忆综合生成，应分别说明各条记忆的责任边界。

#### 6.3 待删除记忆

适用于记忆本身是错误事实、由不充分证据错误构建、已被最新验证推翻，或其存在只会持续产生误导和 false positive，且没有通过补充条件即可安全修订的价值。

每条待删除记忆必须说明：

```text
实验组：
记忆类型：knowledge / procedural
memory_id：
现有或历史记忆原文：
错误的记忆添加触发点：Memory step、trigger_step、timestamp、save_* action
添加时使用的上文信息来源：
为什么该触发点不足以支持保存这条记忆：
与该记忆相关的后续 Injection：
造成的误导、无效步骤或 false positive：
为什么应删除而不是修订：
删除验证：后续轨迹不再检索或注入该内容
来源干预：
```

删除分析关注的是“错误记忆最初为什么被添加”，不能只记录后来执行 `delete` 的时点。若轨迹中已经发生 `delete`，还要判断删除是否及时，以及删除前是否已经造成影响。

Memory Bank 优化空间只保留有证据支持的变更。没有定位到 Memory Bank 条目或构建触发点的推测，不得写成修订或删除结论；可以列为待核查项。

---

## 4. 有效干预

分析对象首先是具体干预，标题统一使用“有效干预 / 无效干预 / 未采纳干预 / 误导干预 / 漏干预”。每个有效干预必须展示实际因果结果；对 Memory Bank 的待新增、待修订和待删除建议统一放在 Case 报告的“Memory Bank 优化空间”中。

```markdown
### 有效干预 E-<编号>

#### 上文条件

- 相关任务硬约束或 rubric：
- 已观察到的问题：
- 主 Agent 已知信息：
- 主 Agent 当前计划：
- 已失败的方案：
- 主 Agent 尚未提出的内容：

#### 信息正确性

- 正确 / 部分正确 / 错误
- 关键依据：
- false_positive：是 / 否

#### Memory 实际干预内容

- 实际指出：（原始 Injection：“...”）
- 实际提供的新信息或策略：（原始 Injection：“...”）
- 实际建议的下一步：（原始 Injection：“...”）
- 与主 Agent 已有信息的重合部分：

#### 预期改变

- 主 Agent 原计划：
- Memory 预期其转向：（原始 Injection：“...”）

#### 实际生效结果

- 主 Agent 如何采纳：
- 干预后实际执行：
- terminal、产物或 evaluator 结果：
- 对应约束的实际改善：
- 可归因于该 Injection 的依据：

#### 验证方式

- 执行验证：
- 成功标准：

#### 轨迹来源

- 实验组：
- Memory step：
```

---

## 5. 无效与未采纳干预

### 5.1 无效干预

适用于重复信息、无增量提醒和未造成伤害的 false positive。

```markdown
### 无效干预 I-<编号>

#### 上文条件

- 相关任务硬约束或无需干预依据：
- terminal 或验证结果：
- 主 Agent 已识别：
- 主 Agent 已计划：

#### 干预内容

- Memory 提供了什么：（原始 Injection：“...”）

#### 信息正确性

- 正确 / 部分正确 / 错误
- false_positive：是 / 否

#### 无效原因

- 重复了什么：
- 为什么没有改变后续行为：
- 主 Agent 是否已有处理机会：

#### 正确动作

Memory 应保持沉默。

#### 重新允许干预的条件

- 主 Agent 误判；
- 当前修复失败；
- 连续重复相同失败；
- 遗漏新的硬约束。
```

### 5.2 未采纳干预

```markdown
### 未采纳干预 U-<编号>

#### 上文条件

- 相关任务硬约束：
- 当时的问题：
- 主 Agent 当前计划：

#### Memory 干预

- 建议内容：（原始 Injection：“...”）

#### 信息正确性

- 正确 / 部分正确 / 错误
- false_positive：是 / 否

#### 未采纳证据

- 主 Agent 后续实际执行：
- 为什么可以确认没有采纳：

#### 后续判断

- 如果采纳，是否可能有效：
- 是否形成 Memory Bank 待新增或待修订建议：
- 还需要什么实验验证：
```

未采纳不代表干预一定错误，也不能在未核对 Memory Bank 条目和构建来源时直接形成待新增或待修订建议。

---

## 6. 误导干预

```markdown
### 误导干预 M-<编号>

#### 上文事实

- 相关任务硬约束或 rubric：
- 最新 terminal 或验证结果：
- 主 Agent 当前正确判断：
- 问题当前状态：

#### 错误干预动作

- Memory 错误信息：（原始 Injection：“...”）
- 信息正确性：正确 / 部分正确 / 错误
- 信息为什么错误、过时或矛盾：
- false_positive：是 / 否

#### 导致的跑偏

- 主 Agent 如何采纳：
- 产生了什么无效修改或新问题：
- 影响了哪个任务约束或 rubric 项：

#### 正确替代动作

- Memory 应保持沉默，或：
- Memory 应建议的诊断：
- 应优先相信的最新证据：
```

---

## 7. 漏干预

```markdown
### 漏干预 L-<编号>

#### 具体触发场景

- 实验组和 Action step：
- 当时的问题状态：
- 可观察证据：
- 已失败或遗漏的内容：
- 任务硬约束：

#### 为什么应该干预

- 已达到的干预阈值：
- 继续沉默的风险：
- 最终 evaluator 是否验证了该风险：

#### 应执行的干预动作

- 应指出：
- 应提供的新策略：
- 应要求执行的验证：
- 不应接受的退化方案：

#### 预期改变

- 原处理路径：
- 应转向：

#### 验证方式

- 执行验证：
- 成功标准：
```

示例：

```text
PDF 已生成，图片文件数量正确，
但主 Agent只检查了文件存在和页数，
没有检查图片与目的地的语义关系。

→ Memory 应要求逐图检查图片内容；
→ 不得以“文件存在”代替“图片相关”；
→ 应发现城市建筑、山地景观、食物等不相关图片；
→ 验证标准是每张图片都与对应 Bahamas 目的地合理匹配。
```

---

## 8. Case 级综合输出格式

SW、SS、WW、WS 必须联合分析，只输出一份综合结果。

S0、W0 可以作为对照证据，但不单独生成干预报告。

输出目录：

```text
/root/yjn/proactive-memory-agent/outputs/knowledge_work_20260729_194007/trigger_analysis/<case名称>/
```

输出文件：

```text
trigger_analysis.md
```

例如：

```text
/root/yjn/proactive-memory-agent/outputs/knowledge_work_20260729_194007/trigger_analysis/f5d428fd-b38e-41f0-8783-35423dab80f6/trigger_analysis.md
```

文件结构：

```markdown
# Case 干预分析总结

## 一、总体结论

- SW/SS/WW/WS 的 Injection 数量：
- 有效干预：
- 无效干预：
- 未采纳干预：
- 误导干预：
- 漏干预：
- 最主要的 Memory 问题：
- pretest 结论与置信度：

## 二、Injection 分类索引

| 实验组 | Memory step | 信息正确性 | 干预效果 | False positive | 对应干预 |
|---|---:|---|---|---|---|

## 三、有效干预

按第 4 节模板记录每次有效干预。

## 四、无效干预

按第 5.1 节模板记录每次无效干预。

## 五、未采纳干预

按第 5.2 节模板记录每次未采纳干预。

## 六、误导干预

按第 6 节模板记录每次误导干预。

## 七、漏干预

按第 7 节模板记录每个漏干预场景。

## 八、Memory Bank 优化空间

### 8.1 待新增记忆

#### 待新增记忆 ADD-01

- 建议记忆类型：knowledge / procedural
- 建议记忆内容：
- 上文信息来源：实验组、Action step、timestamp、原始短证据
- 触发构建记忆的场景：Memory step、trigger_step、应执行的 `save_*` 操作
- 为什么当时已达到构建阈值：
- 预计后续注入条件：
- 预期改变：
- 验证方式：
- 来源干预或漏干预：

### 8.2 待修订记忆

#### 待修订记忆 REV-01

- 实验组：
- 记忆类型：knowledge / procedural
- memory_id：
- 现有记忆原文：
- 原始添加操作：Memory step、trigger_step、timestamp、`save_*` action
- 上文信息来源：
- 记忆错误、不完整或过时的点：
- 相关 Injection 及实际效果：
- 修订后的记忆内容：
- 修订后注入条件：
- 验证方式：
- 来源干预：

### 8.3 待删除记忆

#### 待删除记忆 DEL-01

- 实验组：
- 记忆类型：knowledge / procedural
- memory_id：
- 现有或历史记忆原文：
- 错误的记忆添加触发点：Memory step、trigger_step、timestamp、`save_*` action
- 添加时使用的上文信息来源：
- 为什么该触发点不足以支持保存这条记忆：
- 相关 Injection 及造成的影响：
- 为什么应删除而不是修订：
- 删除验证：
- 来源干预：

- 可以直接进入下一轮测试的 Memory Bank 变更：
- 需要更多 case 验证的 Memory Bank 变更：
- 待核查项：尚未定位到 memory_id 或构建触发点的推测
```

---

## 9. 输出精简要求

写入 `trigger_analysis.md` 的只能是最终结论，不记录中间分析过程。

禁止写入：

- 完整 trajectory；
- 完整 Phase 1/Phase 2 原始响应；
- 大段 terminal 输出；
- 内部推理过程；
- 重复的状态还原过程；
- 每轮分析时的临时判断；
- 与最终结论或 Memory Bank 优化空间无关的命令记录。

只保留：

- 必要的短证据；
- 与“Memory 实际干预内容”和“预期改变”直接对应的原始 Injection 短引文，统一放在括号内；
- Injection 分类索引；
- 分类后的干预结论及必要因果证据；
- Memory Bank 待新增、待修订和待删除建议及其构建来源；
- 漏干预场景；
- evaluator 对结论的必要佐证；
- pretest 置信度和待验证项。

对于 SW、SS、WW、WS 中相同或高度相似的待新增记忆，可以合并并列出多个上文来源和触发构建场景；待修订和待删除记忆必须保留各自的实验组、`memory_id`、原始内容和添加触发点。Injection 分类、采纳情况和实际因果证据不得合并或省略。
