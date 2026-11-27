# 电影视觉语法与镜头语言总体系（Cinematography Knowledge Base）

> **设计原则**：拒绝零散口诀堆砌。本库围绕摄影机在片场真正可控的**六大正交物理维度**与**五大制作支柱**构建，AI 导演只在对应场景按需检索对应章节，确保每一个分镜选择既有电影美学依据，又能在 AI 图像/视频模型里稳定落地。

## 六大可控物理维度（构图决策全景坐标）
每次设计一个镜头，实际上是在以下 6 个正交维度上做明确取舍（详见支柱 1–4）：
1. **景别减法**（远/全/中/近/特——同框塞越少，AI 越稳、情绪越准）
2. **焦段与透视**（24–28mm 空间压迫 / 35–50mm 冷静纪实 / 85–135mm 压缩隔离）
3. **景深焦平面模式**（**虚-实-虚三明治** / 前实-后虚 / 前虚-后实 / 极浅剥离 / 全深景深并行）
4. **平面几何与视框组织**（三分法 / 权力中心对称 / 框中框 / 引导线 / 对角线 / 短边窒息留白 / 微荷兰角）
5. **人物关系与机位角度**（OTS 强弱过肩 / Dirty Single / 纵深错位双人 / 微仰微俯权力视角 / 三层朝向锁）
6. **运动意图与静态预埋**（10 类动机运镜的安全幅度与 M1 反向静态条件）

---

## 五大核心支柱
| 支柱 | 文件 | 解决的核心问题 |
| :--- | :--- | :--- |
| **支柱 1** | [`01_composition_and_optics.md`](01_composition_and_optics.md) | 景别减法、焦段心理、**5 种景深焦平面模式（含虚-实-虚三明治）**、几何框构、人物关系调度与面向视频的动态可演性 |
| **支柱 2** | [`02_lighting_and_color.md`](02_lighting_and_color.md) | 物理动机光源树、光比阶梯与阴影衰减、情绪板四维提取、反“AI 糖水味”肌理词典与服化色相分离 |
| **支柱 3** | [`03_blocking_and_space.md`](03_blocking_and_space.md) | 导演 360° 平面拓扑 → 180° 轴线与合法越轴 → **2D 画面空间四要素与三层朝向锁对照表** → 视锥防空椅 → 单空间多视角切片 → 状态连续性 |
| **支柱 4** | [`04_camera_movement_and_prestaging.md`](04_camera_movement_and_prestaging.md) | 10 类动机运镜图谱、AI 视频安全幅度边界、**M1 静态底图反向预埋硬规则**与双槽 `start + end` 判定 |
| **支柱 5** | [`05_editing_and_rhythm.md`](05_editing_and_rhythm.md) | 剪辑句法（动作/视线/景别阶梯）、听者反应镜优先、呼吸留白防站桩、J/L-Cut 声画错位预埋、全幕 Visual Arc |

## 七大可扩展特殊场景战术库（`special-scenarios/`，按需加载）
| 物理/光学挑战家族 | 文件 | 覆盖高难实战场景 |
| :--- | :--- | :--- |
| **A. 密闭受限空间** | [`confined-spaces.md`](special-scenarios/confined-spaces.md) | 出租车/私家车 4 机位、电梯间、狭窄走廊、楼梯井、小隔间 |
| **B. 反射折射透明介质** | [`reflections-and-glass.md`](special-scenarios/reflections-and-glass.md) | 镜面 45° 避轴与双焦点二选一、玻璃橱窗/车窗透反射叠影、雨夜湿街水面 |
| **C. 极端光照与气象** | [`extreme-light-weather.md`](special-scenarios/extreme-light-weather.md) | 夜雨逆光雨丝、强逆光剪影、单点烛光/手电低照度、限色霓虹、烟雾束光 |
| **D. 发光界面与文字交互** | [`screens-and-text.md`](special-scenarios/screens-and-text.md) | 暗环境手机/电脑面光反打、反应镜与信息特写拆镜、双引号短字、纸质文书 |
| **E. 群像与复杂动作交互** | [`ensemble-and-contact.md`](special-scenarios/ensemble-and-contact.md) | 3+ 人纵深梯次站位、餐桌/会议室防空椅穿帮、递物与肢体接触 `start+end` 拆解 |
| **F. 非常规与主观视角** | [`subjective-and-angles.md`](special-scenarios/subjective-and-angles.md) | 第一人称 POV、无脸纯手桌面俯拍、极低权力仰拍、门缝/百叶窗前景偷窥 |
| **G. 动作冲突与高阶视听配方** | [`action-and-directing-patterns.md`](special-scenarios/action-and-directing-patterns.md) | 起势-撞击-反应拆镜、遮挡擦除藏切点、主观受击、6 套大师质感物理配方与抽帧/穿墙降维表 |
