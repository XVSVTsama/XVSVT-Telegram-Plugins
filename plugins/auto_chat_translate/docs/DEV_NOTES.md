# 1.8.3 设置页性能要点（exteraless）

- 插件自己每写一次设置，Python 端的设置缓存就整体失效，之后每次 get_setting 都要走一次 JNI。
  - 插件重写了 get_setting：在 create_settings 开始后的 1 秒内缓存标量值。
  - set_setting 时清空这个缓存。
- ui_lang 只读一次，存在 _ui_lang。
- _lang_name 的结果按（语言代码，界面语言）缓存。
- exteraless 拨动开关后，会自己调用 refreshItems 重建当前页；返回上一页时，onResume 会比对后重建。
  - 所以开关回调统一用 _switch_cb，或者给 _ui_refresh 传 from_switch=True，在 exteraless 上跳过重建。
  - Nagram XF 不会自己刷新，仍然需要 reload。
- 对话索引：
  - 同时存每个对话的 DC 和用户名（_dlg_meta），有效期 600 秒。
  - 过期后在后台线程重建，期间先用旧索引。
  - 注册 8 秒后预热一次。
  - 搜索时如果索引已超过 30 秒，就同步刷新。
- 日志和记录用 threading.Timer 在后台合并写入，间隔 15 秒（_PERSIST_DELAY）。
- 设置页最多显示 100 条记录和 100 条日志（_REC_SHOW 和 _LOG_SHOW）。
- 翻译文字合并成一张 _T 表。
- mock 测试：tests/mock_heavy_test.py 和 mock_183_test.py。

## 1.8.4：子页设置“改了又弹回去”（exteraless）
- 子页打开以后，exteraless 要在重新生成的设置树里找回它，靠的是入口行的 row_id。
  - row_id 的取值顺序：先用 key，再用 link_alias，最后用标题等内容。
  - _fix_rows 给带副标题的行加了 link_alias（取副标题的 crc），副标题一变 row_id 就跟着变，子页就找不回了。
- 找不回时，子页一直显示打开那一刻的旧数据。用户拨开关时，程序按旧值取反再写回，看起来就是设置弹回去了。
- 修法：给所有子页入口 Text 加一个固定的 key（`act_sub_` + 标题和图标的 crc），只在 exteraless 上加。Text 不会输出 key，所以只影响 row_id，link_alias 照样负责重绘。
- compat_test 新增了一项检查：入口行副标题变化后，子页仍能找回。

## 1.8.5：安全与稳定性审查
- 静态检查：没有 eval、exec、网络、文件、子进程调用；权限只有 messages.read。
- 已知隐私面：
  - 开发者报告和插件记录里有对话名和 id。
  - 复制报告会经过剪贴板。
  - 开启简介翻译后，别人的简介会发给客户端配置的翻译服务。
- 修复内容：
  - 加了 _alive 标志，卸载后所有延时回调、观察者、后台索引、定时写入都直接退出。
  - _register 在已卸载或已注册时不做任何事，防止观察者泄漏。
  - 卸载时取消 Timer，用锁保护最后一次写入。
  - 内存里的状态表用 _trim 设上限：_dedupe 500、_bio_last_rec 300、_state 和 _hid 5000。
  - 后台扫描对话列表时，每条都检查是否越界。
  - 清空日志原本会重建两次，现在只重建一次。
- 无限循环检查：_ui_refresh 只由用户操作触发，create_settings 不写设置；插件自己发起的 dialogTranslate 由 _toggling 忽略。
- mock 测试：tests/mock_185_test.py。

## 1.8.6：日志去敏感化与内存上限
- 每行日志都经过 _scrub 处理：
  - 6 位以上的数字（对话/用户 id、电话号码）替换成 HMAC 匿名编号 x+6 位十六进制。盐来自本机随机生成的 anon_salt，不会写进报告，同一个 id 始终对应同一个编号。
  - @用户名替换成 @***。
  - 单行最长 600 字。
  - 旧日志加载时会统一清洗一遍，其中旧版留下的搜索词替换成 [redacted]。
- 搜索操作只记录字数；环境信息里去掉了设备型号，只保留厂商。
- 内存上限：
  - 日志：最多 1500 行，同时总字数不超过 30 万；超出后从最旧的删到 80%。
  - 其他：记录 500 条，来源 3000 条，简介缓存 200 条，匿名编号缓存 2000 条，各类状态表见 1.8.5。
- mock 测试：tests/mock_186_test.py。

## 1.9.2：频道评论区
- 源码依据（exteraless 979e175 / Nagram XF 9d736f2，两边一致）：
  - ChatActivity.processLoadedDiscussionMessage：`dialogId = arrayList.get(0).getDialogId()`（getDiscussionMessage 返回的讨论组里的转发帖），`args.putLong("chat_id", -dialogId)`，然后 `setThreadMessages(..., originalChat, req.msg_id, ...)`；setThreadMessages 里 `isComments = fwd_from != null && fwd_from.channel_post != 0 && !isTopic`。所以评论区的 dialog_id 是讨论组，不是频道。
  - TranslateController：isDialogTranslatable / isTranslatingDialog / toggleTranslatingDialog / isTranslateDialogHidden / setHideTranslateDialog 全部只有 `long dialogId` 参数，translatingDialogs、translatableDialogs、hideTranslateDialogs 都按 dialogId 存，没有话题 / 评论区维度。
  - ChatActivity.updateTopPanel：`showTranslate = isDialogTranslatable(getDialogId()) && !isTranslateDialogHidden(getDialogId())`，评论模式不另做判断；翻译栏按钮 `toggleTranslatingDialog(getDialogId())`；dialogTranslate / dialogIsTranslatable 处理里只比 `getDialogId() != dialogId`。
  - MessagesController.processLoadedMessages 发 messagesDidLoad 时 args[0] 是讨论组 id，没有线程 id；预加载历史时，客户端在自己的观察者里收到 messagesDidLoad 才 presentFragment 评论区，所以插件收到事件那一刻评论区聊天页可能还没压栈。
  - 评论区（threadMessageId != 0 且不是话题）不建 headerItem，插件的 ⋮ 菜单项在评论区里不出现。
- 结论：1.9.1 在评论区不会漏、不会开错对话，只是记录 / 日志只写讨论组。1.9.2 只加“认出评论区”的显示层：
  - `_cmt_ctx`：从 get_last_fragment() 和它的 fragment 栈（自上而下最多 8 个）里找第一个 getDialogId()==did 的聊天页，isComments 为真才算评论区；频道 id / 帖子号来自 getThreadMessage().messageOwner.fwd_from，取不到时用 replyOriginalChat。
  - 判断时认一次，真正开启（下一帧）时没认出再认一次，解决上面的压栈时序。
  - 记录新增字段 ctx="cmt"、ch、chid、post，读回时校验。
- 用户可见的选择：评论区跟随讨论组（生效范围按群组、例外按讨论组），和客户端“两处共用一个翻译状态”一致；如果按频道算，就会出现“频道例外了，但在评论区开了翻译，讨论组里也跟着被开”的矛盾。
- mock 测试：tests/mock_192_test.py。

## 1.9.3：简介原位译文 + 新对话
- 源码依据（exteraless 979e175 / Nagram XF 9d736f2）：
  - ProfileActivity.getItemViewType：userInfoRow / channelInfoRow / bioRow → VIEW_TYPE_ABOUT_LINK → AboutLinkCell（ProfileActivity 里的匿名子类）。onBindViewHolder：`setTextAndValue(zalgoFilter(about), getString(UserBio | DescriptionPlaceholder), parseLinks)`，parseLinks：用户 true，频道 `isChannel && !megagroup`。
  - AboutLinkCell（两边逐字相同）：setTextAndValue 公开，`text == oldText` 时直接 return；里面做 MessageObject.addLinks、Emoji.replaceEmoji、checkTextLayout（≥4 行出「更多」，NaConfig ShowFullAbout 时不折叠）、updateHeight。私有字段 oldText、valueTextView（13dp 单行、LEFT|BOTTOM、margin 18/10）、container。`drawChild` 返回 false，draw() 里只手动画 container，所以按钮必须加进 container。
  - 源码里的 valueTextView 没有背景；用户截图里的灰色胶囊来自用户自己的版本或主题。所以插件照抄 valueTextView 的背景（有就 newDrawable），没有就自己画一个同色、透明度 0x24 的圆角底。
  - RecyclerListView 的点击监听在 ACTION_DOWN 时只看格子的直接子 View 是否可点；container 不可点，所以点按钮也会触发 processOnClickOrPress（弹出「复制 / 翻译」）。为此按钮的 OnTouch 在 DOWN 时调用 requestDisallowInterceptTouchEvent，RecyclerListView 的 onRequestDisallowInterceptTouchEvent 会执行 cancelClickRunnables(true)。
  - 重绑：notifyItemChanged / notifyDataSetChanged 在 RecyclerView 布局时完成 → View.OnLayoutChangeListener；滚动填充时 RecyclerView 不会自己走 onLayout（它会延后子项的 requestLayout）→ 用 OnChildAttachStateChangeListener，子项在 addView 时触发，这时已经绑定好、还没测量。资料页关闭 → OnAttachStateChangeListener.onViewDetachedFromWindow + BaseFragment.isFinished（公开字段）/ 父布局栈里已经没有它。这三个接口，加上按钮的 OnClick / OnTouch，由同一个 dynamic_proxy 对象实现。
  - ProfileActivity 不调用 PluginViewProxies.release（exteraless 只在 ChatActivity 调用），所以插件自己负责清理。
- 每次布局回调的开销：几个 JNI 调用（getParent、读 oldText、读 valueTextView）。只在文字不对时才调用 setTextAndValue，只在几何变化时才改按钮的 LayoutParams。
- 新对话：TranslateController.checkDialogTranslatable 按 dialogId 计数（普通对话至少看 3 条，60% 可译），达标后 translatableDialogs.add，450ms 后发 dialogIsTranslatable，不看 dialogs_dict。插件新增 `_peer_obj`、`_chat_page`，peer DC 在判断时可以读聊天页的 ChatFull（page=True），后台建索引时不读页面（按线程名 act-dialog-index 判断）。
- mock 测试：tests/mock_193_test.py。

## 1.9.4：例外子页搜索词只在内存里
- 源码依据（exteraless 979e175 / Nagram XF 9d736f2）：
  - exteraless：extera_utils/plugin_loader._serialize_setting_data 里 Input 的 value = `instance.get_setting(key, default)`；Text 的 create_sub_fragment 在序列化时立即调用（每次取树都生成全部子页）。notify_setting_changed：`instance.set_setting(key, value)` 后调 on_change，不重建。PythonPluginsEngine.getSettingsJson 有 500ms 缓存。PluginSettingsActivity.onResume 比对后 rebuildFromEngine；子页靠 fetchJson → resolveSubPageJson 从根树里找回。onFragmentDestroy 只摘监听器，不通知插件。ActionBarLayout.closeLastFragment 先调上一页 onResume，动画结束才销毁当前页（isFinished 在 BaseFragment.onFragmentDestroy 里置真）。
  - Nagram XF：Input 的显示值和写入都走 Java（PluginsController.getPluginSettingString / setPluginSetting），然后 triggerOnChange（在 plugins 队列上）。openSubFragment 在点开时调用子页函数、之后才 presentFragment；pluginSettingsRegistered → reloadSubFragmentSettings 再调一次。返回上一页（onResume）只做 checkTargetSetting，不调用插件。
- 实现：`_q`（键 → (搜索词, 输入时的 get_last_fragment())）；`_exc_query` 在生成子页时检查那一页是否已关闭（`_frag_gone`），已关闭就清；create_settings 开头对所有搜索键做一次同样的检查。get_setting / set_setting 对 `_Q_KEYS` 直接走内存，不落盘。Nagram XF 上 `_q_dirty` 记下客户端写过的键，清空时 `super().set_setting(key, "")`。取不到 fragment 时保留，靠「清除搜索」一行清。
- 已知边界：exteraless 在返回上一页后 500ms 内又立刻打开同一子页，可能拿到缓存的旧树，搜索框里短暂还是旧词；下一次任何重建都会清掉。
- mock 测试：tests/mock_194_test.py；真实 SDK：tests/compat/compat_test.py 第 4b 段。
