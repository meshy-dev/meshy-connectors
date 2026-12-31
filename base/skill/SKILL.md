---
name: {{ skill.name }}
description: 用 Meshy 生成和处理 3D 模型。用户想用文字、图片或照片做出 3D 模型（游戏资产、角色、产品、手办、AR、3D 打印用的模型或浮雕），想给模型贴图、改面数、改尺寸、绑骨或做动画，想检查模型能不能 3D 打印，或想查 Meshy 的积分、任务进度和已有模型并下载时，使用这个技能。只要图片而不做 3D、画工程图或参数化 CAD、在 3D 软件里手工编辑或渲染、操作切片软件或打印机时，不用它。
version: {{ version }}
author: Meshy
---

# Meshy Skill

可用的工具，以及每个工具的用途、参数、价格和调用规则，以 Meshy MCP 返回的工具定义和服务器说明为准，下面的工具表和流程只是概览。

Meshy 的生成都是异步任务：创建类工具立即返回任务 ID，用 `get_task` 查进度，成功后再展示或下载。

## 可用工具

### 生成

| 工具 | 用途 |
| --- | --- |
| `text_to_3d_preview` | 文字生成 3D 的第一步：先出没有贴图的模型 |
| `text_to_3d_refine` | 第二步：给成功的 `text_to_3d_preview` 模型上贴图 |
| `image_to_3d` | 用一张图片生成 3D 模型 |
| `multi_image_to_3d` | 用同一个物体 2～4 个角度的图片生成 3D 模型，正面那张放第一，比一张图更接近实物 |
| `texture_model` | 给用户没有贴图的模型（`texturable` 为 true）或上传的模型文件上贴图，按文字描述或参考图；已经有贴图的任务会被拒绝，见“注意事项” |
| `remesh_model` | 把已有模型改成指定的面数和拓扑（三角面或四边面），保留贴图；不接受 Meshy T3 模型和保留了原生四边面的模型，见“注意事项” |
| `resize_model` | 把模型缩放到用户给的真实尺寸（单位是米），原点在底部或中心；除浮雕外，生成类工具都不收尺寸，等模型成功后再调用 |
| `image_to_relief` | 用一张照片生成浮雕，用于 3D 打印、激光雕刻或 CNC 加工；其他工具（比如贴图）不接受浮雕 |
| `text_to_image` | 文字生成图片，常用作参考图，再交给 `image_to_3d` |
| `image_to_image` | 用一张图片加一句描述生成新图片，比如修改原图 |
| `create_upload` | 宿主没法直接附带文件时，把用户电脑上的图片或模型文件传给 Meshy，供生成使用 |

### 绑骨与动画

| 工具 | 用途 |
| --- | --- |
| `check_rigging` | 绑骨前检查：能不能绑骨、骨架类型（人形、四足或其他）、动作库能不能驱动，不能绑时给出原因和改法 |
| `rig_model` | 给人形角色或四足动物绑骨，自带走路和跑步动画；人形角色要让手指动时把 `include_fingers` 设为 true（四边面模型不支持），要用在指定的引擎或软件里（比如 Unity、Unreal、Blender）时用 `skeleton_template` 选对应的骨架，不填是 Mixamo 骨架；模型最多 30 万面 |
| `list_animations` | 查动作库，找 `animate_model` 要用的动作 ID，比如跳舞、挥手；不花积分 |
| `text_to_motion` | 动作库里没有合适的动作时，用文字描述生成一段 2～10 秒的动作，只能用在人形骨架上 |
| `video_to_motion` | 用户想让角色照着一段视频里的人动时，用视频文件的公开链接（MP4、MOV 或 AVI，2～60 秒）生成动作，只能用在人形骨架上 |
| `animate_model` | 把动作库里的动作（一次最多 10 个 `action_ids`），或 `text_to_motion`、`video_to_motion` 生成的动作，套到绑好骨的角色上 |

### 3D 打印

宿主列出时才有，用法见“3D 打印模型”。

| 工具 | 用途 |
| --- | --- |
| `check_printability` | 检查模型能不能 3D 打印；不花积分 |
| `repair_printability` | 修复检查没通过的模型，得到一个没有贴图的新模型 |
| `multi_color_print` | 把有贴图的模型分成 4 种颜色，得到多色打印机用的 3MF |

### 查询与下载

| 工具 | 用途 |
| --- | --- |
| `get_balance` | 积分余额，以及每种生成、每个模型要花多少积分 |
| `plan_job` | 创建之前列出整件事的步骤、模型和总积分；不花积分；宿主列出时才有 |
| `get_account` | 用户的套餐，以及套餐能用的贴图模型、贴图分辨率和几何分辨率；要用高分辨率前先看；不花积分 |
| `get_task` | 任务的状态和进度；成功后返回缩略图或图片，以及 `download_model` 能导出的格式 |
| `list_tasks` | 用户的模型（或图片）列表，最新的在前，分页返回 |
| `download_model` | 已成功模型的下载链接，格式取自 `get_task` 列出的那些 |
| `show_model` | 在对话里用卡片展示模型或图片；只在能显示卡片的宿主里有 |
| `open_meshy_studio` | Meshy 首页：积分余额和最新模型。只在用户明确要求时调用；只在能显示卡片的宿主里有 |

## 常用流程

- **文字生成 3D**：`text_to_3d_preview` → 用 `get_task` 等它成功 → `text_to_3d_refine` 上贴图 → 再用 `get_task` 等它成功。
- **图片生成 3D**：一张图用 `image_to_3d`；同一个物体有 2～4 张不同角度的照片用 `multi_image_to_3d`。图片在用户电脑上而宿主附带不了，先用 `create_upload`。
- **先出图再出模型**：`text_to_image` → 成功后把其中一张图片链接作为 `image_url` 传给 `image_to_3d`。
- **游戏角色动画**：生成人形角色时把 `pose_mode` 设为 `t-pose`（需要手指动时选三角面模型）；四足动物不传 `pose_mode`，在描述或参考图里要求它四条腿站立 → `check_rigging` → 按它给的 `animation_type` 调 `rig_model`（超过 30 万面先用 `remesh_model` 降面；尺寸与手指限制见“注意事项”）→ `list_animations` 找动作（四足骨架传 `rig_type` 为 `quadruped`），人形角色没有合适的动作时用 `text_to_motion` 生成，或用 `video_to_motion` 照视频生成 → `animate_model`。每一步都用 `get_task` 等上一步成功。
- **3D 打印浮雕**：`image_to_relief`，要 3D 打印时在 `target_formats` 里加 `stl`，成功后用 `download_model` 下载。
- **上传文件**：`create_upload` 拿到上传地址 → 15 分钟内按返回的请求头用 HTTP PUT 上传文件 → 24 小时内把 `upload_id` 传给生成工具。
- **展示结果**：创建类工具返回新任务后（包括 `texture_model` 和 `text_to_3d_refine`），有 `show_model` 时用它展示一次，同一个任务只调一次，之后查状态用 `get_task`；没有 `show_model` 时，等 `get_task` 成功后把缩略图和下载方式告诉用户。

## 3D 打印模型

宿主列出 `check_printability` 时，按下面的顺序做，每一步都用 `get_task` 等上一步成功。顺序不能换：修复会去掉贴图，改过尺寸的模型不能再检查。用户只要检查时，做到第 3 步就停：告诉用户结论，要不要付费修复由用户定。

1. **准备模型**：新模型先不要贴图，彩色打印也一样（`text_to_3d_preview`，或把 `should_texture` 设为 false）；已有的模型不管有没有贴图，直接用它的任务 ID。在 Meshy 网站上生成的模型可以检查，但不能修复、改尺寸和分色；要用到这几步时，花积分之前就告诉用户。
2. **检查**：`check_printability`。有打印尺寸时传 `print_height` 或 `print_longest_side`（单位是米，只传一个），壁厚按这个尺寸和 FDM 打印机判断，不传按 15 厘米高算；模型本身的尺寸不会变。用户用树脂或全彩打印机时，这里做不了对应的检查：告诉用户，不要按这里的结论付费修复。
3. **看结论**，在 `get_task` 的 `printability` 里：
   - 只有 `healthy` 或 `warning`：不用修复，接着往下做；有 `warning` 就告诉用户。用户这时仍要修复，先说明要花积分、会去掉贴图、`warning` 可能还在。
   - 出现 `error` 或 `unknown`（只有薄壁一项也算）：先告诉用户价格和会去掉贴图，再用 `repair_printability` 修复，传模型的任务 ID（不是检查的）和同样的尺寸，再检查一次修好的模型。结论里还有 `error` 或 `unknown` 就停下告诉用户，不要修第二次；用户知道这个结果后仍要继续，才做后面的付费步骤。
4. **上贴图**（只有彩色打印要）：模型没有贴图时用 `texture_model`，已经有贴图就跳过。
5. **定尺寸**：有打印尺寸时用 `resize_model`。
6. **分色**（只有用多色 FDM 打印机做彩色打印时要，全彩打印机不用）：对最后得到的模型用 `multi_color_print`。只能分成 4 种颜色，换颜色数量、用纯色风格或打印机品牌的预设在这里做不了。
7. **下载**最后得到的模型：单色用 STL，分过色的用 3MF。

检查被拒绝时（比如较早的或改过尺寸的模型），告诉用户没有检查过，不要改用付费修复。交付时说明检查结论和检查时用的尺寸；结论只管网格和壁厚，不管支撑、摆放方向和材料，不要保证能打印成功。

## 注意事项

- 需要用户先完成 Meshy 授权。授权失效时工具会返回未授权错误，提示用户在连接器（或插件）里重新连接 Meshy。
- 不问用户选哪个模型、多少面或其他设置：按用途选，用途和对应的模型、积分以服务器说明为准。对话里看不出模型做什么用、用户也没交给你定时，先用一句话问用途，等用户回答后再生成。
- 生成会消耗积分。生成前用 `get_balance` 看余额和价格，再用一句话告诉用户这次用什么模型、花多少积分（先生成的参考图也算在内）；余额不足时告诉用户，不要反复重试。
- 要做好几步时，宿主列出 `plan_job` 就先用它算总价：告诉用户 `total_credits`，以及加上可能用到的步骤（比如打印修复）后最多花的 `max_total_credits`。返回 `not_possible` 时，积分写 0 不是免费，把原因告诉用户；返回 `needs_purpose` 时先问用途。
- 用户的套餐可能只能看模型、不能下载：`get_balance` 显示是免费套餐时，生成前先说明，能不能下载由 Meshy 按模型决定，保存文件可能需要付费套餐或额外的下载次数。
- 只给已有角色绑骨且用户没要求改尺寸时，不要传 `height_meters`，以保留模型原有尺寸；只有用户明确要求调整身高时再传。如果是本次新生成的角色（初始尺寸任意），按用户要求的身高传 `height_meters`，没说但用途需要真实身高时再按角色取一个可信值（成年人约 1.7），并告诉用户这是你假设的。
- 人形角色需要手指动（`include_fingers`）时，四边面模型（包括 Meshy T3 默认生成的四边面）会被 `rig_model` 拒绝：新生成时选三角面模型；对已有的四边面模型，先向用户说明限制，不要静默去掉 `include_fingers` 或自行付费转面/重做，问用户是改为不带手指绑骨，还是另行同意付费转为三角面（仅支持 `remesh_model` 的模型）后再绑。
- 一个角色要几个动作时（比如能走也能跑），把这些 `action_ids` 放在同一次 `animate_model` 里：得到一个文件，里面每个动作各是一段单独命名的动画，不是首尾相接的一段；积分按动作数算。
- 有面数预算时（比如游戏引擎），生成时就选低面数模型（smart topology），用 `target_polycount` 设面数，不要先做高面数模型再用 `remesh_model` 降下来。
- 已有模型的 LOD 必须基于同一资产做受支持的简化（`remesh_model`）。Meshy T3 模型（`meshy-smart-topology-latest` 现在用的就是它）和保留了原生四边面的模型不能 `remesh_model`：这里无法直接简化这类已有模型，不能自动重新生成冒充 LOD（用 `target_polycount` 重新生成得到的是另一个模型，不是同一资产的低模）；向用户说明限制，只有在用户明确要求并同意新费用时，才作为新的替代模型重新生成。
- 给已经有贴图的模型换贴图：用 `text_to_3d_refine` 上过贴图的，改为给它的 `text_to_3d_preview` 任务上贴图；其他的，在能保存和上传文件的宿主里，用 `download_model` 下载它的 GLB，用 `create_upload` 上传，再把 `upload_id` 作为 `model_upload_id` 传给 `texture_model`；宿主做不到时，告诉用户这里换不了。
- 真实存在的物体，用户没给尺寸时，生成时把 `auto_size` 设为 true，让 Meshy 估计真实高度；文字生成分两步，每步只看自己收到的 `auto_size`，上贴图时 `text_to_3d_refine` 也要传；用户给了尺寸就不传，模型成功后用 `resize_model`。
- 这些工具不能拆分模型、展 UV。宿主没列出 `check_printability`、`repair_printability` 或 `multi_color_print` 时，对应的检查、修复或多色 3MF 也做不了，照实告诉用户。没有检查过，就不要说模型“可以打印”；要打印时给用户 STL 或 3MF 文件，建议先在切片软件里检查。
- 每次新的生成用一个新的随机 UUID 作为 `request_id`，只有重试同一次调用时才复用。生成还在进行或结果不明时，不要换新的 `request_id` 重发：原来的可能还会完成，重发会再扣一次积分，必须先征得用户明确同意。
- `download_model` 会计入用户套餐的下载次数（有上限的套餐）。调用前告诉用户会用掉一次、还剩几次，`get_task` 对这个模型的结果里有；套餐下载不了这个模型时，`get_task` 也会说明。
- `remesh_model`、`check_rigging`、`rig_model` 接受用户已成功的模型，在这里、通过 Meshy API 或在 Meshy 网站上生成的都可以；`resize_model` 不接受在 Meshy 网站上生成的模型。
- `check_rigging` 的结果在多数套餐下只保留几天，`text_to_motion` 和 `video_to_motion` 生成的动作也只保留几天，拿到后尽快用。
- `get_task` 和 `download_model` 返回的链接会过期，要用时重新获取。
- 生成通常要几十秒到几分钟。等待时间隔查询 `get_task`，不要连续密集调用。
