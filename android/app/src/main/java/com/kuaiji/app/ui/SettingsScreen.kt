package com.kuaiji.app.ui

import android.Manifest
import android.content.ClipData
import android.content.Intent
import android.os.Build
import android.widget.Toast
import androidx.core.content.FileProvider
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kuaiji.app.KuaijiApp
import com.kuaiji.app.data.AppSettings
import com.kuaiji.app.data.NoteBus
import com.kuaiji.app.floatball.FloatBallService
import com.kuaiji.app.util.SyncBundle
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlin.math.roundToInt

/**
 * 设置页：分组与桌面版 pages/settings.py 对齐
 * 外观 / 识字 / 截图 / 笔记库 / 悬浮窗 / 快捷入口 / 数据 / 关于。
 * 所有偏好存 AppSettings（SharedPreferences + Compose 状态），改完即时生效。
 */
@Composable
fun SettingsScreen(
    overlayOk: Boolean,
    ballOn: Boolean,
    noteCount: Int,
    draftCount: Int,
    queueCount: Int,
    onBack: () -> Unit,
    onRequestOverlay: () -> Unit,
    onStartBall: () -> Unit,
    onStopBall: () -> Unit,
) {
    val notifPerm = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val store = (ctx.applicationContext as KuaijiApp).store
    var syncBusy by remember { mutableStateOf(false) }
    var shareOpen by remember { mutableStateOf(false) }

    // 导出：生成 .kuaiji 共享包，走系统分享面板发给另一端
    val shareExport = {
        if (!syncBusy) {
            syncBusy = true
            scope.launch {
                val res = withContext(Dispatchers.IO) {
                    runCatching { SyncBundle.export(ctx, store.helper) }
                }
                res.onSuccess { r ->
                    try {
                        val uri = FileProvider.getUriForFile(ctx, "${ctx.packageName}.fileprovider", r.file)
                        val send = Intent(Intent.ACTION_SEND).apply {
                            type = "application/zip"
                            putExtra(Intent.EXTRA_STREAM, uri)
                            clipData = ClipData.newRawUri("快记共享包", uri)
                            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                        }
                        ctx.startActivity(Intent.createChooser(send, "发送共享包到另一端"))
                    } catch (e: Throwable) {
                        Toast.makeText(ctx, "共享失败：${e.message}", Toast.LENGTH_LONG).show()
                    }
                }.onFailure {
                    Toast.makeText(ctx, "导出失败：${it.message}", Toast.LENGTH_LONG).show()
                }
                syncBusy = false
            }
        }
    }
    // 导入：选电脑版导出的 .kuaiji 包，按 sync_uid 合并去重
    val importLauncher = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null && !syncBusy) {
            syncBusy = true
            scope.launch {
                val res = withContext(Dispatchers.IO) {
                    runCatching {
                        ctx.contentResolver.openInputStream(uri)?.use { SyncBundle.import(ctx, store.helper, it) }
                            ?: error("读不到这个文件")
                    }
                }
                res.onSuccess { r ->
                    NoteBus.notifyChanged()
                    Toast.makeText(
                        ctx,
                        "导入完成：新增 ${r.added} · 更新 ${r.updated} · 跳过 ${r.skipped} · 闪卡 +${r.cardsAdded}",
                        Toast.LENGTH_LONG,
                    ).show()
                }.onFailure {
                    Toast.makeText(ctx, "导入失败：${it.message}", Toast.LENGTH_LONG).show()
                }
                syncBusy = false
            }
        }
    }

    Column(Modifier.fillMaxSize().background(Bg)) {
        KTopBar("设置", "SETTINGS", onBack = onBack)
        LazyColumn(
            Modifier.fillMaxSize(),
            contentPadding = PaddingValues(start = 20.dp, end = 20.dp, top = 10.dp, bottom = 30.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            // ------------------------------------------------ 外观
            item {
                SectionCard("外观") {
                    ChoiceRow(
                        "主题",
                        options = listOf("蓝白" to "light", "深色" to "dark"),
                        selected = AppSettings.uiTheme,
                    ) { v ->
                        AppSettings.updateTheme(v)
                        applyThemeMode(v)
                        FloatBallService.refresh(ctx)
                    }
                    Spacer(Modifier.height(8.dp))
                    ChoiceRow(
                        "字体大小",
                        options = listOf("小" to "small", "中" to "medium", "大" to "large"),
                        selected = AppSettings.fontScale,
                    ) { AppSettings.updateFontScale(it) }
                    Spacer(Modifier.height(8.dp))
                    ChoiceRow(
                        "字体",
                        options = listOf("系统黑体" to "sans", "系统宋体" to "serif", "等宽" to "mono", "手写体" to "cursive"),
                        selected = AppSettings.fontFamily,
                    ) { AppSettings.updateFontFamily(it) }
                    Spacer(Modifier.height(8.dp))
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Text("界面语言", fontSize = 13.sp, color = TextBody)
                        Spacer(Modifier.weight(1f))
                        Pill("简体中文", selected = true, onClick = null)
                    }
                    Spacer(Modifier.height(6.dp))
                    NoteText("主题/字号/字体改完立刻生效。界面语言目前为简体中文（English 文案仍在逐页补齐中）。")
                }
            }

            // ------------------------------------------------ 识字
            item {
                SectionCard("识字") {
                    ChoiceRow(
                        "识别语言",
                        options = listOf("中英混合" to "mixed", "仅中文" to "zh", "仅英文" to "en"),
                        selected = AppSettings.ocrLanguage,
                    ) { AppSettings.updateOcrLanguage(it) }
                    Spacer(Modifier.height(8.dp))
                    NoteText("截屏识字：内置 PP-OCRv4 检测 + PP-OCRv5 中文/英文识别离线模型 → 版面整理（去页眉页脚、接折行、提标题、分段、滤掉缩略图小字）→ 评估低置信行并标「待核对」。当前：${AppSettings.ocrLanguageLabel()}。")
                }
            }

            // ------------------------------------------------ 截图
            item {
                SectionCard("截图") {
                    SwitchRow(
                        "截屏后框选区域",
                        checked = AppSettings.regionCapture,
                    ) { AppSettings.updateRegionCapture(it) }
                    Spacer(Modifier.height(4.dp))
                    NoteText("开启后截屏先到框选页：拖四个角选区域（带 3× 放大镜），可点「整屏识别」跳过；关闭则直接整屏识字。")
                    Spacer(Modifier.height(8.dp))
                    SwitchRow(
                        "存入前预览",
                        checked = AppSettings.previewBeforeSave,
                    ) { AppSettings.updatePreviewBeforeSave(it) }
                    Spacer(Modifier.height(4.dp))
                    NoteText("开启后，截屏识字完成会自动打开整理页先看结果；关闭则只发通知（通知里有「撤销 / 去整理」）。")
                    Spacer(Modifier.height(8.dp))
                    SwitchRow(
                        "低置信标「待核对」",
                        checked = AppSettings.markLowConfidence,
                    ) { AppSettings.updateMarkLowConfidence(it) }
                    Spacer(Modifier.height(4.dp))
                    NoteText("识字置信低时在笔记库标「待核对」，详情页显示疑似识别不准的行 + 可恢复被过滤内容。")
                }
            }

            // ------------------------------------------------ 笔记库
            item {
                SectionCard("笔记库") {
                    SwitchRow(
                        "列表显示原图缩略图",
                        checked = AppSettings.showThumbnails,
                    ) { AppSettings.updateShowThumbnails(it) }
                    Spacer(Modifier.height(8.dp))
                    ChoiceRow(
                        "搜索范围",
                        options = listOf("全部" to "all", "标题" to "title", "正文" to "body", "标签" to "tags", "图片" to "image"),
                        selected = AppSettings.searchScope,
                    ) { AppSettings.updateSearchScope(it) }
                    Spacer(Modifier.height(6.dp))
                    NoteText("搜索支持模糊匹配（多关键词、跳字缩写、错别字容错）与相关度排序；选「图片」只搜图片信息（图中文字 OCR、图表代码、表格数据、公式、文件名等）。列表卡片右侧显示原图缩略图；笔记库搜索可在顶部「范围」临时切换，默认值在这里设。")
                }
            }

            // ------------------------------------------------ 复习与每日一句
            item {
                SectionCard("复习与每日一句") {
                    var rt by remember { mutableStateOf(AppSettings.reviewTags) }
                    var lt by remember { mutableStateOf(AppSettings.lineTags) }
                    Text("进复习池的标签（逗号分隔）", fontSize = 12.sp, color = TextBody)
                    Spacer(Modifier.height(6.dp))
                    PaperField(
                        value = rt, onValueChange = { rt = it; AppSettings.updateReviewTags(it) },
                        placeholder = "学习,科研,读书,教程", singleLine = true,
                        textStyle = androidx.compose.ui.text.TextStyle(fontSize = 13.sp, color = TextMain),
                    )
                    Spacer(Modifier.height(8.dp))
                    Text("进「每日一句」的标签（逗号分隔）", fontSize = 12.sp, color = TextBody)
                    Spacer(Modifier.height(6.dp))
                    PaperField(
                        value = lt, onValueChange = { lt = it; AppSettings.updateLineTags(it) },
                        placeholder = "诗词,摘抄,灵感", singleLine = true,
                        textStyle = androidx.compose.ui.text.TextStyle(fontSize = 13.sp, color = TextMain),
                    )
                    Spacer(Modifier.height(6.dp))
                    NoteText("复习池按 1→3→7→21→60→180 天排期，每天最多 3 条，记得/没记住在「笔记库 → 今天要翻」里点。每日一句从命中上面标签的笔记里按天轮换一句，显示在记笔记首页和笔记库。详情页可单篇强制加入/退出复习。")
                }
            }

            // ------------------------------------------------ 悬浮窗（桌面叫法；手机端就是悬浮球）
            item {
                SectionCard("悬浮窗") {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(
                                when {
                                    !overlayOk -> "悬浮球还没开启"
                                    ballOn -> "悬浮球运行中"
                                    else -> "悬浮球已就绪"
                                },
                                fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextMain,
                            )
                            Spacer(Modifier.height(4.dp))
                            Text(
                                when {
                                    !overlayOk -> "需要「显示在其他应用上层」权限：开着球，在任何界面点一下就能截屏识字"
                                    ballOn -> "点球截屏识字 · 长按扇形展开（截图 / 随手写 / 笔记库 / 搜索 / 隐藏）"
                                    else -> "点右侧按钮把球放到屏幕上"
                                },
                                fontSize = 12.sp, color = TextBody, lineHeight = 18.sp,
                            )
                        }
                        Spacer(Modifier.width(10.dp))
                        when {
                            !overlayOk -> PrimaryButton("去开启", onClick = {
                                if (Build.VERSION.SDK_INT >= 33) {
                                    try {
                                        notifPerm.launch(Manifest.permission.POST_NOTIFICATIONS)
                                    } catch (_: Throwable) {
                                    }
                                }
                                onRequestOverlay()
                            })
                            ballOn -> SecondaryButton("关闭", onClick = onStopBall)
                            else -> PrimaryButton("开启悬浮球", onClick = onStartBall)
                        }
                    }
                    Spacer(Modifier.height(12.dp))
                    SliderRow(
                        label = "大小",
                        valueText = "${AppSettings.floatSizeDp} dp",
                        value = AppSettings.floatSizeDp.toFloat(),
                        range = 32f..96f,
                        steps = 31,
                    ) { raw ->
                        val snapped = (raw / 2f).roundToInt() * 2
                        if (snapped != AppSettings.floatSizeDp) {
                            AppSettings.updateFloatSize(snapped)
                            FloatBallService.refresh(ctx)
                        }
                    }
                    Spacer(Modifier.height(4.dp))
                    ChoiceRow(
                        "球体",
                        options = listOf("渐变蓝" to "gradient", "墨黑" to "ink", "跟随主题" to "auto"),
                        selected = AppSettings.floatStyle,
                    ) {
                        AppSettings.updateFloatStyle(it)
                        FloatBallService.refresh(ctx)
                    }
                    Spacer(Modifier.height(8.dp))
                    SliderRow(
                        label = "透明度",
                        valueText = "${AppSettings.floatOpacity}%",
                        value = AppSettings.floatOpacity.toFloat(),
                        range = 30f..100f,
                        steps = 13,
                    ) { raw ->
                        val snapped = (raw / 5f).roundToInt() * 5
                        if (snapped != AppSettings.floatOpacity) {
                            AppSettings.updateFloatOpacity(snapped)
                            FloatBallService.refresh(ctx)
                        }
                    }
                    Spacer(Modifier.height(6.dp))
                    NoteText("大小 32–96 dp（步进 2）、球体三选、透明度 30–100%（步进 5），默认 70% 半透明。两套球体都是多段半透明渐变，展开的扇形按钮保持清晰；运行中改动立刻生效。")
                }
            }

            // ------------------------------------------------ 快捷入口（桌面「快捷键」的手机适配）
            item {
                SectionCard("快捷入口") {
                    InfoRow("截图识字", "点一下悬浮球（可框选区域）")
                    InfoRow("随手写", "长按悬浮球 → 随手写，回车入库")
                    InfoRow("打开笔记库", "长按悬浮球 → 笔记库")
                    InfoRow("搜索笔记", "长按悬浮球 → 搜索（支持 #标签）")
                    InfoRow("划词存", "任意应用选中文字 → 分享 → 快记")
                    InfoRow("剪贴板存一条", "记笔记页按钮 / 桌面快捷方式")
                    InfoRow("桌面静态快捷方式", "剪贴板 / 随手写 / 搜索")
                    Spacer(Modifier.height(6.dp))
                    NoteText("手机没有全局键盘快捷键（桌面四组 Ctrl 组合键无法照搬）；Android 10+ 也限制后台读剪贴板，所以「划词存」走系统分享，剪贴板存入在应用前台或快捷方式里触发。")
                }
            }

            // ------------------------------------------------ 数据
            item {
                SectionCard("数据") {
                    InfoRow("笔记库", "$noteCount 条")
                    InfoRow("记笔记 · 草稿", "$draftCount 篇")
                    InfoRow("笔记工坊 · 待整理", "$queueCount 条")
                    Spacer(Modifier.height(8.dp))
                    Text("双端笔记共享（.kuaiji）", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = TextMain)
                    Spacer(Modifier.height(4.dp))
                    NoteText("导出小包（笔记 + 原图 + 闪卡）发给电脑版；或选电脑版导出的包合并进来。按同步 ID 去重：两边改过的取更新时间新的，旧版本跳过，重复导入不会变两份，也不会删本地已有笔记。草稿/工坊/设置不进包。")
                    Spacer(Modifier.height(8.dp))
                    PrimaryButton(
                        if (syncBusy) "处理中…" else "共享与迁移…",
                        onClick = { if (!syncBusy) shareOpen = true },
                        modifier = Modifier.fillMaxWidth(),
                        enabled = !syncBusy,
                    )
                    Spacer(Modifier.height(8.dp))
                    NoteText("点进去再选「导出全部笔记」或「导入对方笔记」；导入不会覆盖本地更新的版本，也不会删本地已有笔记。")
                    Spacer(Modifier.height(8.dp))
                    NoteText("数据保存在这台手机的私有目录；除了主动导出的共享包，不会上传到任何服务器（离线互传）。界面、图标、配色与桌面版同一套。")
                }
            }

            // ------------------------------------------------ 关于
            item {
                SectionCard("关于") {
                    Text("快记 Android 1.4.2", fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = TextMain)
                    Spacer(Modifier.height(4.dp))
                    NoteText("三层结构：记笔记（草稿）→ 笔记工坊（整理）→ 笔记库（收藏）。1.4.2 多级操作改版：笔记详情把 10+ 个导出/复制按钮收成右上角「导出」二级选择中心（按「笔记软件 / 办公文档」分组，支持原文或原文+译文，再进系统分享选择目标软件）；闪卡、贴屏、原图、删除收进「更多」；搜索与库筛选收进「筛选」二级弹窗；设置页双端共享收进「共享与迁移…」；小工具集中到「小工具」弹窗。1.4.1 搜索加强：模糊搜索（多关键词、跳字缩写、错别字容错、相关度排序）+ 搜图片信息（图中文字 OCR、图表代码、表格数据、公式、文件名与类型词）；1.4.0 支持导出 Markdown / HTML / Word / 印象笔记 / 复制；1.3.0 记笔记加图直接识别图中文字；1.2.x 识字升级 PP-OCRv5 并修正悬浮球扇形顺序；1.1.x 双端共享包与桌面能力补齐。")
                }
            }
        }
        if (shareOpen) {
            ActionHubDialog(
                title = "共享与迁移",
                subtitle = "双端笔记共享（.kuaiji）：笔记 + 原图 + 闪卡；草稿 / 工坊 / 设置不进包",
                onDismiss = { shareOpen = false },
                sections = listOf(
                    HubSection("生成与发送", listOf(
                        HubOption(
                            title = "导出全部笔记",
                            subtitle = "生成 .kuaiji 共享包，下一步用系统分享发给电脑版或另一端",
                            badge = "导出",
                            enabled = !syncBusy,
                            onClick = { shareOpen = false; shareExport() },
                        ),
                    )),
                    HubSection("接收与合并", listOf(
                        HubOption(
                            title = "导入对方笔记",
                            subtitle = "选择电脑版导出的 .kuaiji 包按同步 ID 合并：两边改过的取较新版本，不删本地已有笔记",
                            badge = "导入",
                            enabled = !syncBusy,
                            onClick = { shareOpen = false; if (!syncBusy) importLauncher.launch(arrayOf("*/*")) },
                        ),
                    )),
                ),
            )
        }
    }
}

@Composable
private fun SectionCard(title: String, content: @Composable () -> Unit) {
    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(RadiusCard))
            .background(Card)
            .border(1.dp, Hairline, RoundedCornerShape(RadiusCard))
            .padding(14.dp),
    ) {
        Text(title, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = TextMuted, letterSpacing = 1.sp)
        Spacer(Modifier.height(10.dp))
        content()
    }
}

@Composable
private fun NoteText(text: String) {
    Text(text, fontSize = 11.sp, color = TextMuted, lineHeight = 17.sp)
}

@Composable
private fun InfoRow(label: String, value: String) {
    Row(
        Modifier.fillMaxWidth().padding(vertical = 3.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(label, fontSize = 13.sp, color = TextBody)
        Spacer(Modifier.width(14.dp))
        Text(
            value,
            modifier = Modifier.weight(1f),
            fontSize = 13.sp,
            color = TextMain,
            fontWeight = FontWeight.Medium,
            textAlign = TextAlign.End,
            lineHeight = 18.sp,
        )
    }
}

/** 左边的设置名 + 右边胶囊单选（2–3 个选项）。 */
@Composable
private fun ChoiceRow(
    label: String,
    options: List<Pair<String, String>>,
    selected: String,
    onSelect: (String) -> Unit,
) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(label, fontSize = 13.sp, color = TextBody)
        Spacer(Modifier.weight(1f))
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
            options.forEach { (text, value) ->
                Pill(text, selected = selected == value) { onSelect(value) }
            }
        }
    }
}

@Composable
private fun Pill(text: String, selected: Boolean, onClick: (() -> Unit)?) {
    val shape = RoundedCornerShape(50)
    val mod = Modifier
        .clip(shape)
        .background(if (selected) PrimarySoft else TagBg)
        .border(1.dp, if (selected) Primary else TagBorder, shape)
        .let { if (onClick != null) it.clickable { onClick() } else it }
        .padding(horizontal = 10.dp, vertical = 5.dp)
    Text(
        text,
        modifier = mod,
        fontSize = 11.sp,
        color = if (selected) Primary else TagText,
        fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
        textAlign = TextAlign.Center,
        maxLines = 1,
    )
}

@Composable
private fun SwitchRow(label: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(label, fontSize = 13.sp, color = TextBody, modifier = Modifier.weight(1f))
        Switch(
            checked = checked,
            onCheckedChange = onChange,
            colors = SwitchDefaults.colors(
                checkedThumbColor = OnPrimary,
                checkedTrackColor = Primary,
                checkedBorderColor = Primary,
                uncheckedThumbColor = Color.White,
                uncheckedTrackColor = SurfaceDeep,
                uncheckedBorderColor = Border,
            ),
        )
    }
}

@Composable
private fun SliderRow(
    label: String,
    valueText: String,
    value: Float,
    range: ClosedFloatingPointRange<Float>,
    steps: Int,
    onChange: (Float) -> Unit,
) {
    var current by remember(value) { mutableStateOf(value) }
    Column(Modifier.fillMaxWidth()) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(label, fontSize = 13.sp, color = TextBody)
            Spacer(Modifier.weight(1f))
            Text(valueText, fontSize = 12.sp, color = TextMain, fontWeight = FontWeight.Medium)
        }
        Slider(
            value = current,
            onValueChange = { current = it },
            onValueChangeFinished = { onChange(current) },
            valueRange = range,
            steps = steps,
            colors = SliderDefaults.colors(
                thumbColor = Primary,
                activeTrackColor = Primary,
                inactiveTrackColor = SurfaceDeep,
                activeTickColor = Color.Transparent,
                inactiveTickColor = Color.Transparent,
            ),
        )
    }
}