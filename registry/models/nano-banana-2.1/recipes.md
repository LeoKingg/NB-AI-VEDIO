# Nano Banana 2.1 实战配方库（英文正文 + 必附中文对照）

> 使用本库中任一英文模板写入分幕手册时，必须同时填写 `prompt_cn: |` 供创作者无障碍审阅（缺失中文对照会触发门禁 P0 阻断）。示范以写实电影为例；拍摄 AI 漫剧或风格化剧目时，请将画风与肌理句按 `00_style_matrix.md` 替换为对应笔触词。正文严禁出现 UI、安全区、字幕区等平台元词、教材外号与静帧运镜动词。

---

## 配方 1｜复杂空间与严格视线留白救场（正向空间写法）
- **英文 `prompt`**：
```text
A 9:16 vertical contemporary Chinese realist film still for a narrative short. Image 1 is the character reference: preserve the 30-year-old woman's exact facial bone structure, damp wispy bangs, and dark charcoal wool coat. Image 2 defines the dim rainy taxi cabin lighting and wet glass mood. Frame a 50mm eye-level medium close-up with a blurred dark front-seat headrest occupying the far-right foreground edge within ten percent of the frame width, placing the woman clearly in the left third with open dark cabin space to her right and dark shadow along the lower third. Her torso faces right in a three-quarter profile, eyes locked sharply off-frame toward the upper-right rearview mirror, lips gently closed in anticipation. Cool pale cyan streetlight reflects faintly on her cheekbone while the cabin walls remain plain, dark, and unmarked, with fine 35mm film grain and natural skin texture in a clean, uncluttered frame.
```
- **中文对照 `prompt_cn`**：
```text
一张 9:16 竖屏当代中国现实主义剧情短片电影剧照。图1为人物参考：保持30岁女性精确的五官骨相、微湿碎发与深炭灰羊毛大衣；图2提供昏暗雨夜出租车内光比与湿润车窗氛围。采用 50mm 眼平中近景构图，极度虚化的深色前排头枕仅在画面极右前景边缘占画宽约10%，女性清晰落位于画面左三分之一，右侧留出开阔深暗车厢空间，下方三分之一沉入暗影。她躯干朝右呈三分之二侧脸，目光锐利盯向画外右上方车内后视镜，双唇轻闭蓄势。微弱冷青街灯反光轻映颧骨，车厢其余墙面保持素净深暗，带细微 35mm 胶片颗粒与真实皮肤肌理，画面干净平整。
```

---

## 配方 2｜屏幕 / 招牌精准短文字救场（双引号 + 纯物理留白）
- **英文 `prompt`**：
```text
A 9:16 vertical 85mm close-up film still in a dim taxi backseat at night. Image 1 provides the dark cabin lighting and rain-streaked window background. Positioned cleanly in the upper-middle half of the frame while the lower third remains dark, out-of-focus seat fabric, a woman's left hand holds an older smartphone with a diagonally cracked glass screen. The dim glowing screen displays only clean white sans-serif text reading "Missed Call (3)" near the top over a plain dark slate wallpaper, casting faint cool blue light onto her fingertips. The background window blurs into soft amber and cyan rain bokeh. Fine 35mm film grain, natural skin texture, clean uncluttered composition.
```
- **中文对照 `prompt_cn`**：
```text
一张 9:16 竖屏深夜出租车后座 85mm 局部特写剧照。图1提供昏暗车厢光比与雨夜车窗后景。主体清晰落位于画面中上半部，下方三分之一留出深暗虚化的座椅布面空白；女性左手握住一部屏幕右上角有斜裂纹的旧手机。微弱发亮的素净暗灰屏保上方仅清晰显示简洁的白色无衬线短字“Missed Call (3)”，屏幕冷蓝微光轻照指尖。后景雨滴车窗虚化成柔和暖黄与冷青光斑。细微 35mm 胶片颗粒，真实手部皮肤肌理，整体构图干净平整。
```

---

## 配方 3｜同机位语义遮罩编辑：单点精修 & 首→尾帧链式派生（Keep-List 前置）

### 3A｜同图对话式单点精修（`Change only X`）
- **英文 `prompt`**：
```text
Edit the attached image. Keep the woman's exact facial features, damp wispy hair, dark charcoal wool coat, camera angle, framing, and rain-streaked taxi window background completely unchanged, and keep all existing objects in the cabin exactly as they are. Change only the lighting on the woman's face so that a subtle cool blue glow from the phone below softly illuminates her chin and lower jaw.
```
- **中文对照 `prompt_cn`**：
```text
编辑所附图片。严格保持女性的五官特征、微湿碎发、深炭灰羊毛大衣、镜头角度、构图裁切与雨滴车窗后景完全不变，车厢内原有物件维持原样。仅修改女性面部的光线，增加一束来自下方手机屏幕的微弱冷蓝光轻柔照亮她的下巴与下颌缘。
```

### 3B｜同机位首→尾帧链式派生（以过审首帧为图 1，锁定几何并绑定物理地标）
- **英文 `prompt`**：
```text
Edit Image 1 directly as the locked base photograph. Keep the exact room architecture, window, sheer white curtain, wall clock, pendant lamp, wooden dining table, glass tabletop, wooden chairs, camera angle, framing, and warm golden afternoon light from Image 1 pixel-aligned and completely unchanged. Change only the action of the seated 8-year-old boy on the left wooden chair near the window curtain: strictly preserve his exact face, cropped black hair, and faded blue-and-white striped t-shirt from Image 1, shifting his posture so his gaze lowers gently and his small right hand rests flat on the glass tabletop above the tucked blue postcard corner, while his 35-year-old mother seated on the right wooden chair near the wall clock stays in her exact seat smiling warmly toward him.
```
- **中文对照 `prompt_cn`**：
```text
直接将图1作为锁定底图进行原位编辑。严格保持图1中的房间建筑结构、窗户、旧白纱帘、挂钟、吊灯、实木餐桌、玻璃桌面、木椅、机位构图与暖金午后光线处于原始像素位置且完全不变。仅改变坐在窗帘一侧左侧木椅上8岁男孩的动作：严格保留图1中他的五官特征、短黑寸头与洗白蓝白条纹T恤，调整为视线微垂、小右手平贴于玻璃桌面压着蓝色明信片一角的上方；靠挂钟墙一侧右侧木椅上的35岁母亲维持原坐姿，面朝男孩温和微笑。
```

---

## 配方 4｜16:9 反均码脸双视图选角根底图 & 跨龄 `i2i` 血统衍生（Google Flow 主力）

### 4A｜根角色双视图（文生图 `t2i` · 先定脸）
- **英文 `prompt`**：
```text
A 16:9 widescreen contemporary Chinese realist film casting sheet photographed on 35mm color negative film with fine natural grain, authentic slightly warm-yellow Asian skin tone and visible pores, against a plain seamless matte medium-grey studio backdrop lit by soft directional single-side key light that gently sculpts facial bone structure without color cast. On the left half, a sharp front-facing head-and-shoulders close-up of an ordinary 24-year-old Chinese man: lean slightly elongated square-oval bone structure, narrow monolids with subtly drooping outer corners, natural sparse eyebrows, straight nose bridge with slightly broad nostrils, fuller lower lip gently closed in a calm neutral expression, a faint tiny mole below his left cheekbone, slightly coarse short black hair with an uneven natural hairline. On the right half, a full-body front standing portrait of the exact same man with a lean slightly slumped posture, wearing a washed slightly wrinkled white cotton long-sleeve shirt, worn dark-grey straight trousers, and plain worn black leather shoes, arms resting naturally at his sides. Clean, uncluttered seamless grey frame containing only the two character views.
```
- **中文对照 `prompt_cn`**：
```text
一张 16:9 宽屏当代华语现实主义电影选角定妆设定图，35mm 彩色负片细颗粒质感，真实微黄亚洲肤色与可见毛孔，纯净平整哑光中灰棚拍背景，柔和定向单侧主光轻勾面部骨骼立体感且无环境色偏。画面左半侧为24岁普通中国青年正面肩部以上高清脸部特写：瘦削微长的方圆脸骨相，略窄单眼皮配微垂眼尾，自然淡眉，直鼻梁配微宽鼻翼，下唇略厚轻闭呈沉静中性神情，左颧骨下方有一颗极淡小黑痣，略粗糙短黑发配自然微不规则发际线；画面右半侧为同一青年的正面完整全身站姿，身形偏瘦略微含胸，穿洗过微皱的纯白长袖棉衬衫、旧深灰直筒长裤与普通旧黑皮鞋，双臂自然垂放。整幅纯灰底画面干净平整，仅包含人物双视图。
```

### 4B｜同根底图跨龄 / 换装衍生（图生图 `i2i --ref` · 锁骨相与独家锚点）
- **英文 `prompt`**：
```text
A 16:9 widescreen contemporary Chinese realist film casting sheet on a plain seamless matte medium-grey backdrop with soft directional single-side key light and 35mm fine film grain. Image 1 is the sole identity anchor for the same man: strictly preserve his exact lean elongated bone structure, narrow drooping monolids, slightly broad nostrils, and the faint tiny mole below his left cheekbone, while naturally aging him twenty-four years to age 48 with greying temples, a slightly receding hairline, deeper frown lines, crow's feet, light under-eye bags, and thin black half-rim reading glasses. On the left half, a sharp front-facing head-and-shoulders close-up with lips gently closed in a weary, restrained expression. On the right half, a full-body front standing portrait of the same 48-year-old man with slightly rounded shoulders, wearing a faded light-grey fine-check cotton long-sleeve shirt, worn charcoal straight trousers, and scuffed black leather shoes, arms hanging naturally at his sides. Clean seamless grey frame containing only the two views.
```
- **中文对照 `prompt_cn`**：
```text
一张 16:9 宽屏当代华语现实主义电影选角定妆设定图，纯净哑光中灰背景、柔和定向单侧光与 35mm 细颗粒。图1为同一男性的唯一骨相锚：严格保留其瘦削微长脸骨相、略窄微垂单眼皮、微宽鼻翼与左颧骨下方极淡小黑痣，将其自然推演老去24年至48岁中年态，两鬓花白、发际线微退、眉心川字纹与眼尾鱼尾纹加深、眼下略现眼袋并佩戴细黑半框老花镜。画面左半侧为正面肩部以上高清脸部特写，双唇轻闭神情疲惫隐忍；画面右半侧为同一48岁男性正面完整全身站姿，双肩微显生活重压略含胸，穿洗旧浅灰细格纹长袖棉衬衫、旧炭灰直筒西裤与磨损黑皮鞋，双臂自然垂放。纯灰底画面干净平整，仅包含人物双视图。
```

---

## 配方 5｜跨景切特写多图重组（Camera Reframe · 允许重排构图）
- **英文 `prompt`**：
```text
Create a new 16:9 widescreen contemporary Chinese realist cinema still by combining elements from the provided images. Take the aged dark-brown wooden dining tabletop grain, lightly scratched clear glass surface, and low-saturation late-autumn slanting window sunlight from Image 1, and combine them with the frail 72-year-old silver-haired Chinese man's weathered hands and worn dark-blue knit sweater cuff from Image 2. Frame an 85mm tight high-angle close-up looking down onto the lower-left glass tabletop: his wrinkled, age-spotted trembling right fingertips rest lightly on the dusty glass directly above a nearly bleached-white ocean postcard corner tucked beneath, beside a cooled ceramic teacup and folded black half-rim reading glasses, with shallow cinematic depth of field, natural contact shadows, and fine 35mm color negative film grain.
```
- **中文对照 `prompt_cn`**：
```text
融合所提供参考图要素创作一张全新的 16:9 宽银幕当代华语现实主义电影剧照。沿用图1的陈旧深棕实木桌面木纹、微刮花透明玻璃表面与暮秋低饱和斜阳窗光，结合图2中72岁银发中国老者枯瘦布满皱纹的双手与洗旧深蓝粗线毛衣袖口。采用 85mm 紧凑高角度微俯特写拍向玻璃桌面左下角：他布满老年斑、微微颤抖的右手食指轻触积灰玻璃，正下方压着彻底褪白的海洋明信片一角，旁有一杯凉透的旧陶瓷清茶与合起的黑框半框老花镜，浅电影景深、真实接触阴影与 35mm 彩色负片细颗粒。
```
