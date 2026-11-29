# 电影视觉语法与镜头语言总体系（Cinematography Knowledge Base）

> **设计原则与防抄红线**：本库围绕摄影机在片场真正可控的**六大正交物理维度**与**五大制作支柱**构建，写实短片、高留存连载短剧、AI 漫剧与高频视频改编共用物理底盘、按需切换画风与节奏开关。**本目录及各支柱内的分类外号与英文术词仅作选型索引，严禁直接写入生图或视频 Prompt 正文。**

## 六大可控物理维度（构图决策全景坐标）
每次设计一个镜头，实际上是在以下 6 个正交维度上做明确取舍（详见支柱 1–4）：
1. **景别减法**（远/全/中/近/特——同框塞越少，AI 越稳、情绪越准）
2. **焦段与透视**（24–28mm 空间压迫 / 35–50mm 冷静纪实 / 85–135mm 压缩隔离；严禁中近景超载塞全景）
3. **景深焦平面模式**（前中后三层纵深 / 前实-后虚 / 前虚-后实 / 极浅单点微距 / 全深景深并行）
4. **平面几何与视框组织**（三分法 / 权力中心对称 / 框中框 / 引导线 / 对角线 / 短边窒息留白 / 微荷兰角）
5. **人物关系与机位角度**（过肩强弱联系 / 疏离单人 / 纵深错位双人 / 微仰微俯权力视角 / 三层朝向锁）
6. **运动意图与静态预埋**（10 类动机运镜的安全幅度与 M1 反向静态预埋红线）

---

## 五大核心支柱

| 支柱 | 文件 | 解决的核心问题 |
| :--- | :--- | :--- |
| **支柱 1** | [`01_composition_and_optics.md`](01_composition_and_optics.md) | 景别减法、焦段承载红线、5 种景深焦平面物理译法与 4 条防呆红线、平面视框、人物关系与动态可演性 |
| **支柱 2** | [`02_lighting_and_color.md`](02_lighting_and_color.md) | 物理动机光源树、光比衰减与接触阴影、情绪板四维提取、**写实 + AI 漫剧双阵营反廉价质感词典**与服化色相分离 |
| **支柱 3** | [`03_blocking_and_space.md`](03_blocking_and_space.md) | 导演 360° 拓扑 → 180° 轴线 → 2D 空间译法与三层朝向锁 → 独立单空间 L1/L2/L3 与 5 项几何事实卡 → 视锥防空椅与连续性 |
| **支柱 4** | [`04_camera_movement_and_prestaging.md`](04_camera_movement_and_prestaging.md) | 10 类动机运镜图谱、AI 视频安全幅度与 I2V 护栏、M1 静态底图反向预埋硬规则与双槽 `start + end` 判定 |
| **支柱 5** | [`05_editing_and_rhythm.md`](05_editing_and_rhythm.md) | 剪辑句法、**精品短片 vs 连载短剧/漫剧分流节奏**、Seedance 4 秒下限对齐、J/L-Cut 声画错位与全幕视觉弧线 |

## 七大可扩展特殊场景战术库（`special-scenarios/`，按需加载）

| 物理/光学挑战家族 | 文件 | 覆盖高难实战场景 |
| :--- | :--- | :--- |
| **A. 密闭受限空间** | [`confined-spaces.md`](special-scenarios/confined-spaces.md) | 出租车/私家车 4 机位、电梯间、狭窄走廊、楼梯井、小隔间 |
| **B. 反射折射透明介质** | [`reflections-and-glass.md`](special-scenarios/reflections-and-glass.md) | 镜面 45° 避轴与双焦点二选一、玻璃橱窗/车窗透反射叠影、雨夜湿街水面 |
| **C. 极端光照与气象** | [`extreme-light-weather.md`](special-scenarios/extreme-light-weather.md) | 夜雨逆光雨丝、强逆光剪影、单点烛光/手电低照度、限色霓虹、烟雾束光 |
| **D. 发光界面与文字交互** | [`screens-and-text.md`](special-scenarios/screens-and-text.md) | 暗环境手机/电脑面光反打、反应镜与信息特写拆镜、双引号短字、纸质文书 |
| **E. 群像与复杂动作交互** | [`ensemble-and-contact.md`](special-scenarios/ensemble-and-contact.md) | 3+ 人纵深梯次站位、餐桌/会议室防空椅穿帮、递物与肢体接触 `start+end` 拆解 |
| **F. 非常规与主观视角** | [`subjective-and-angles.md`](special-scenarios/subjective-and-angles.md) | 第一人称 POV、无脸纯手桌面俯拍、极低权力仰拍、门缝/百叶窗前景遮挡 |
| **G. 动作冲突与高阶视听配方** | [`action-and-directing-patterns.md`](special-scenarios/action-and-directing-patterns.md) | 起势-撞击-反应拆镜、遮挡擦除藏切点、主观受击、6 套大师质感物理配方与抽帧/穿墙降维表 |
