---
name: meshy-staging-skill
description: Meshy 3D 生成技能 - 文字或图片生成 3D 模型、给模型上贴图、生成图片、绑骨和动画、重拓扑、浮雕、查看进度和积分、下载模型
version: 0.1.1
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
| `texture_model` | 给用户没有贴图的模型（`texturable` 为 true）或上传的模型文件上贴图，按文字描述或参考图 |
| `remesh_model` | 把模型改成指定的面数和拓扑（三角面或四边面），保留贴图，比如满足游戏引擎的面数预算 |
| `image_to_relief` | 用一张照片生成浮雕，用于 3D 打印、激光雕刻或 CNC 加工；其他工具（比如贴图）不接受浮雕 |
| `text_to_image` | 文字生成图片，常用作参考图，再交给 `image_to_3d` |
| `image_to_image` | 用一张图片加一句描述生成新图片，比如修改原图 |
| `create_upload` | 宿主没法直接附带文件时，把用户电脑上的图片或模型文件传给 Meshy，供生成使用 |

### 绑骨与动画

| 工具 | 用途 |
| --- | --- |
| `check_rigging` | 绑骨前检查：能不能绑骨、骨架类型（人形、四足或其他）、动作库能不能驱动，不能绑时给出原因和改法 |
| `rig_model` | 给人形角色或四足动物绑骨，自带走路和跑步动画；人形角色要让手指动时把 `include_fingers` 设为 true（四边面模型不支持）；模型最多 30 万面 |
| `list_animations` | 查动作库，找 `animate_model` 要用的动作 ID，比如跳舞、挥手；不花积分 |
| `text_to_motion` | 动作库里没有合适的动作时，用文字描述生成一段 2～10 秒的动作，只能用在人形骨架上 |
| `animate_model` | 把动作库里的动作或 `text_to_motion` 生成的动作套到绑好骨的角色上，生成一段动画 |

### 查询与下载

| 工具 | 用途 |
| --- | --- |
| `get_balance` | 积分余额，以及每种生成、每个模型要花多少积分 |
| `get_task` | 任务的状态和进度；成功后返回缩略图或图片，套餐能下载时还列出 `download_model` 能导出的格式（`formats`） |
| `list_tasks` | 用户的模型（或图片）列表，最新的在前，分页返回 |
| `download_model` | 已成功模型的下载链接，格式取自 `get_task` 列出的那些 |
| `show_model` | 在对话里用卡片展示模型或图片；只在能显示卡片的宿主里有 |
| `open_meshy_studio` | Meshy 首页：积分余额和最新模型。只在用户明确要求时调用；只在能显示卡片的宿主里有 |

## 常用流程

- **文字生成 3D**：`text_to_3d_preview` → 用 `get_task` 等它成功 → `text_to_3d_refine` 上贴图 → 再用 `get_task` 等它成功。
- **图片生成 3D**：一张图用 `image_to_3d`；同一个物体有 2～4 张不同角度的照片用 `multi_image_to_3d`。图片在用户电脑上而宿主附带不了，先用 `create_upload`。
- **先出图再出模型**：`text_to_image` → 成功后把其中一张图片链接作为 `image_url` 传给 `image_to_3d`。
- **游戏角色动画**：生成时把 `pose_mode` 设为 `t-pose` → `check_rigging` → 按它给的 `animation_type` 调 `rig_model`（超过 30 万面先用 `remesh_model` 降面）→ `list_animations` 找动作（四足骨架传 `rig_type` 为 `quadruped`），人形角色没有合适的动作时用 `text_to_motion` 生成 → `animate_model`。每一步都用 `get_task` 等上一步成功。
- **3D 打印浮雕**：`image_to_relief`，要 3D 打印时在 `target_formats` 里加 `stl`，成功且 `get_task` 列了 `formats` 后用 `download_model` 下载。
- **上传文件**：`create_upload` 拿到上传地址 → 15 分钟内按返回的请求头用 HTTP PUT 上传文件 → 24 小时内把 `upload_id` 传给生成工具。
- **展示结果**：创建类工具返回新任务后（包括 `texture_model` 和 `text_to_3d_refine`），有 `show_model` 时用它展示一次，同一个任务只调一次，之后查状态用 `get_task`；没有 `show_model` 时，等 `get_task` 成功后把缩略图告诉用户，`get_task` 列了 `formats` 时再说能下载哪些格式，没列不提下载。
- **在网站上查看**：创建类工具或 `get_task` 的结果里有 `web_url` 时，除了上一条的展示，再告诉用户可以在 Meshy 网站上查看这个任务，并给出这个链接（在对话里只能看到缩略图，在网站上能转动查看 3D 模型）。在告诉用户任务已建好或结果出来时给一次，同一个任务不重复（用户要下载而套餐不能下载时例外，见注意事项）；多步流程（预览→上贴图、绑骨→动画）给最新那一步的链接，前面的不必再给。结果里没有 `web_url` 时不提在网站上查看，也不要自己拼链接。

## 注意事项

- 需要用户先完成 Meshy 授权。授权失效时工具会返回未授权错误，提示用户在连接器（或插件）里重新连接 Meshy。
- 不问用户选哪个模型、多少面或其他设置：按用途选，用途和对应的模型、积分以服务器说明为准。对话里看不出模型做什么用、用户也没交给你定时，先用一句话问用途，等用户回答后再生成。
- 生成会消耗积分。生成前用 `get_balance` 看余额和价格；它显示积分不够、或套餐不支持用户要做的事时告诉用户，结果里有 `upgrade_url` 就一起给出。
- 工具调用被拒、说套餐不支持或积分不够时，把工具返回的原因告诉用户，工具附了升级链接就一起给出。没有升级链接就不给，不要自己拼链接。额度上限是团队、工作区或 API key 的，让用户找管理员，不给升级链接。不要反复重试。
- 每次新的生成用一个新的随机 UUID 作为 `request_id`，只有重试同一次调用时才复用。生成还在进行或结果不明时，不要换新的 `request_id` 重发：原来的可能还会完成，重发会再扣一次积分，必须先征得用户明确同意。
- 只下载 `get_task` 列了 `formats` 的模型。用户要下载、而这个成功的模型没列 `formats` 时，告诉用户当前套餐不能下载这个模型，`get_balance` 的结果里有 `upgrade_url` 就一起给出；有 `web_url` 时可以再给一次，让用户在网站上查看（这是「同一个任务给一次」的例外）。没列 `formats` 的模型生成成功时不主动提下载，只按「在网站上查看」那条给 `web_url`。
- `download_model` 会计入有上限套餐的每月下载次数。调用前告诉用户会用掉一次；还剩几次以 `get_balance` 的说明为准，不要只凭里面的数字推断用户能下载。
- `remesh_model`、`check_rigging`、`rig_model` 接受用户已成功的模型，在这里、通过 Meshy API 或在 Meshy 网站上生成的都可以。
- `check_rigging` 的结果在多数套餐下只保留几天，`text_to_motion` 生成的动作也只保留几天，拿到后尽快用。
- 除 `web_url` 外，`get_task` 和 `download_model` 返回的链接都会过期，要用时重新获取。
- 生成通常要几十秒到几分钟。等待时间隔查询 `get_task`，不要连续密集调用。
