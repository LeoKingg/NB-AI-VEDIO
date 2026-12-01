# Nano Banana 2.1 实战配方库（英文正文 + 必附中文对照）

> 使用本库任一英文模板写入分幕手册时，必须同时填写 `prompt_cn: |`（缺失触发 P0 阻断）。示范以写实电影为例；拍摄风格化剧目时按 `00_style_matrix.md` 替换画风句。严禁写入 UI/安全区/字幕区元词、教材外号与静帧运镜动词。

---

## 配方 1｜复杂空间与严格视线留白救场（正向空间写法）
- **英文 `prompt`**：
```text
A 9:16 vertical contemporary Chinese realist film still. Image 1 is the character reference: preserve the 30-year-old woman's facial bone structure, damp wispy bangs, and dark charcoal wool coat. Image 2 defines the dim rainy taxi cabin lighting and wet window mood. Frame a 50mm eye-level medium close-up with a blurred dark front headrest occupying the far-right foreground edge, placing the woman in the left third with open dark cabin space to her right and deep shadow along the lower third. Her torso faces right in three-quarter profile, eyes locked off-frame toward the upper-right rearview mirror, lips gently closed. Pale cyan streetlight reflects faintly on her cheekbone while the cabin walls remain plain and dark, with fine 35mm grain and natural skin texture.
```
- **中文对照 `prompt_cn`**：
```text
一张 9:16 竖屏当代中国现实主义电影剧照。图1为人物参考：保持30岁女性的五官骨相、微湿碎发与深炭灰羊毛大衣；图2提供昏暗雨夜出租车光比与湿润车窗氛围。50mm 眼平中近景，虚化的深色前排头枕仅占前景极右边缘，女性落位左三分之一，右侧留出深暗车厢空间，下方三分之一沉入暗影。她躯干朝右呈三分之二侧脸，目光盯向画外右上方后视镜，双唇轻闭。微弱冷青街灯反光映于颧骨，车厢墙面素净深暗，35mm 细颗粒与真实皮肤肌理。
```

---

## 配方 2｜屏幕 / 招牌精准短文字救场（双引号 + 物理留白）
- **英文 `prompt`**：
```text
A 9:16 vertical 85mm close-up film still in a dim taxi backseat at night. Image 1 provides the dark cabin lighting and rain-streaked window background. Positioned in the upper-middle half while the lower third remains dark, out-of-focus seat fabric, a woman's left hand holds an older smartphone with a diagonally cracked glass screen. The dim screen displays only clean white sans-serif text reading "Missed Call (3)" near the top over a plain dark slate wallpaper, casting faint cool blue light onto her fingertips. The background window blurs into soft amber and cyan rain bokeh. Fine 35mm film grain, natural skin texture.
```
- **中文对照 `prompt_cn`**：
```text
一张 9:16 竖屏深夜出租车后座 85mm 局部特写剧照。图1提供昏暗车厢光比与雨夜车窗后景。主体落位中上半部，下方三分之一留出虚化深暗座椅布面；女性左手握着屏幕右上角有斜裂纹的旧手机。素净暗灰屏保上方仅清晰显示白色无衬线短字“Missed Call (3)”，冷蓝微光轻照指尖。后景雨滴车窗虚化为柔和暖黄与冷青光斑，35mm 细颗粒与真实手部肌理。
```

---

## 配方 3｜同机位语义遮罩编辑 & 首→尾帧链式派生（Keep-List 前置）
- **英文 `prompt`**：
```text
Edit Image 1 directly as the locked base photograph. Keep the exact room architecture, window, sheer curtain, wall clock, wooden table, chairs, camera angle, framing, and warm afternoon light from Image 1 pixel-aligned and unchanged. Change only the action of the seated boy on the left chair near the window: keeping his exact face, cropped hair, and faded blue-and-white striped t-shirt identical to Image 1, shift his posture so his gaze lowers gently and his right hand rests flat on the glass tabletop over the blue postcard corner, while his mother on the right chair near the wall clock stays in her exact seat smiling softly.
```
- **中文对照 `prompt_cn`**：
```text
直接将图1作为锁定底图进行原位编辑。严格保持图1中的房间结构、窗户、白纱帘、挂钟、实木餐桌、木椅、机位构图与午后暖光处于原像素位置不变。仅改变坐在窗边左侧木椅上男孩的动作：保持其五官、短寸头与蓝白条纹T恤与图1完全一致，改为视线微垂、右手平贴于玻璃桌面蓝色明信片一角上方；靠挂钟墙右侧木椅上的母亲维持原坐姿温和微笑。
```

---

## 配方 4｜16:9 反均码脸双视图根底图 & 跨龄 `i2i` 血统衍生（Google Flow 主力）

### 4A｜根角色双视图（`t2i` · 先定脸）
- **英文 `prompt`**：
```text
A 16:9 widescreen contemporary Chinese realist film casting sheet on 35mm color negative film with fine grain, natural warm-yellow Asian skin tone and visible pores, against a plain seamless matte medium-grey backdrop lit by soft directional single-side key light. On the left half, a sharp front head-and-shoulders close-up of an ordinary 24-year-old Chinese man: lean slightly elongated square-oval bone structure, narrow monolids with subtly drooping outer corners, sparse eyebrows, straight nose with slightly broad nostrils, fuller lower lip gently closed in a calm neutral expression, a faint tiny mole below his left cheekbone, slightly coarse short black hair. On the right half, a full-body front standing portrait of the exact same man in a washed wrinkled white cotton shirt, worn dark-grey trousers, and plain worn black leather shoes. Clean seamless grey frame with only the two views.
```
- **中文对照 `prompt_cn`**：
```text
一张 16:9 宽屏当代华语现实主义电影选角设定图，35mm 细颗粒、真实微黄肤色与毛孔，纯哑光中灰底柔和定向单侧主光。左半侧为24岁普通中国青年正面头肩特写：瘦削微长方圆骨相、微垂单眼皮、自然淡眉、微宽鼻翼、下唇略厚轻闭中性神情、左颧骨下方极淡小痣、微糙短黑发；右半侧为同一人穿洗皱白棉衬衫、旧深灰长裤与旧黑皮鞋的正面全身站姿。纯灰底画面干净平整，仅含双视图。
```

### 4B｜同根底图跨龄 / 换装衍生（`i2i --ref` · 锁骨相与独家锚点）
- **英文 `prompt`**：
```text
A 16:9 widescreen contemporary Chinese realist film casting sheet on a plain seamless matte medium-grey backdrop with soft directional single-side key light and 35mm fine grain. Image 1 is the sole identity anchor for the same man: strictly preserve his lean elongated bone structure, narrow drooping monolids, slightly broad nostrils, and the faint mole below his left cheekbone, while naturally aging him to age 48 with greying temples, slightly receding hairline, deeper frown lines, crow's feet, light under-eye bags, and thin black half-rim reading glasses. Left half: sharp front head-and-shoulders close-up with a weary restrained expression. Right half: full-body front standing portrait in a faded light-grey plaid cotton shirt, worn charcoal trousers, and scuffed black leather shoes. Clean seamless grey frame with only the two views.
```
- **中文对照 `prompt_cn`**：
```text
一张 16:9 宽屏当代华语现实主义电影选角设定图，纯哑光中灰底柔和单侧光与 35mm 细颗粒。图1为同一男性的唯一骨相锚：严格保留瘦削微长骨相、微垂单眼皮、微宽鼻翼与左颧骨下方极淡小痣，自然推演老去至48岁，两鬓花白、发际线微退、川字纹与鱼尾纹加深、微现眼袋并戴细黑半框老花镜。左半侧正面头肩特写神情疲惫隐忍；右半侧穿洗旧浅灰格棉衬衫、旧炭灰西裤与旧黑皮鞋的正面全身站姿。纯灰底干净平整，仅含双视图。
```

---

## 配方 5｜跨景切特写多图重组（Camera Reframe · 允许重排构图）
- **英文 `prompt`**：
```text
Create a new 16:9 cinema still by combining elements from the provided images. Take the dark-brown wooden tabletop texture, scratched clear glass surface, and low-saturation late-autumn slanting sunlight from Image 1, and combine them with the frail 72-year-old silver-haired Chinese man's weathered hands and worn dark-blue knit sleeve from Image 2. Frame an 85mm tight high-angle close-up looking down onto the lower-left glass tabletop: his wrinkled trembling right fingertips rest lightly on the dusty glass above a nearly bleached-white ocean postcard corner, beside a cooled teacup and folded reading glasses, with shallow depth of field and fine 35mm film grain.
```
- **中文对照 `prompt_cn`**：
```text
融合所提供参考图要素创作一张全新的 16:9 电影剧照。沿用图1的深棕实木桌面材质、微刮花透明玻璃与暮秋低饱和斜阳，结合图2中72岁银发老者枯瘦布满皱纹的双手与洗旧深蓝粗线毛衣袖口。采用 85mm 紧凑高角度微俯特写拍向玻璃桌面左下角：他布满老年斑的微颤右手食指轻触积灰玻璃，下方压着彻底褪白的明信片一角，旁有一杯凉透清茶与合起的老花镜，浅景深与 35mm 细颗粒。
```
