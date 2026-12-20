package com.kuaiji.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kuaiji.app.data.AppSettings
import com.kuaiji.app.data.Flashcard
import com.kuaiji.app.util.Review
import com.kuaiji.app.util.TextUtil
import java.time.LocalDateTime

/** 间隔复习：一次一条，先露标题 + 前几行；记得 / 没记住（退回明天）/ 用起来（跳详情）。 */
@Composable
fun ReviewScreen(vm: MainViewModel, onOpenNote: (Long) -> Unit, onClose: () -> Unit) {
    // 本次进入时固定这一批：复习后条目的到期时间变化，不能把队列重新洗掉（否则会跳过下一条）
    val session = remember {
        Review.dueNotes(vm.allNotes(), AppSettings.reviewTagSet(), LocalDateTime.now(), Review.DAY_LIMIT)
    }
    var index by remember { mutableIntStateOf(0) }
    var doneCount by remember { mutableIntStateOf(0) }
    val total = session.size
    val current = session.getOrNull(index)

    Column(Modifier.fillMaxSize().background(Bg)) {
        KTopBar("今天要翻", "REVIEW", onBack = onClose)
        if (current == null) {
            Column(
                Modifier.fillMaxSize().padding(30.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Center,
            ) {
                Text(
                    if (total == 0) "今天不用翻" else "今天翻完了 · $doneCount 条",
                    fontSize = 18.sp, fontWeight = FontWeight.Bold, color = TextMain,
                )
                Spacer(Modifier.height(10.dp))
                Text(
                    if (total == 0) "复习池里暂时没有到期的笔记。把标签「学习 / 科研 / 读书 / 教程」下的笔记，或在详情里点「加入复习」，就会按 1→3→7→21→60→180 天排期；每天最多翻 3 条。"
                    else "记住的笔记会按 1→3→7→21→60→180 天拉长间隔；没记住的明天再见。",
                    fontSize = 13.sp, color = TextMuted, lineHeight = 21.sp, textAlign = TextAlign.Center,
                )
            }
        } else {
            Column(Modifier.fillMaxSize().padding(horizontal = 20.dp, vertical = 12.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("第 ${index + 1} / $total 条", fontSize = 12.sp, color = TextMuted)
                    Spacer(Modifier.weight(1f))
                    if (current.tags.isNotEmpty()) {
                        current.tags.take(3).forEach { t -> TagChip(t); Spacer(Modifier.width(6.dp)) }
                    }
                    TagChip("第 ${current.reviewStep.coerceAtLeast(1)} 阶", ChipTone.Accent)
                }
                Spacer(Modifier.height(12.dp))
                Column(
                    Modifier
                        .weight(1f)
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(RadiusCard))
                        .background(Card)
                        .border(1.dp, Hairline, RoundedCornerShape(RadiusCard))
                        .verticalScroll(rememberScrollState())
                        .padding(20.dp),
                ) {
                    Text(
                        current.title.ifBlank { "无标题" },
                        fontSize = 21.sp, fontWeight = FontWeight.Bold, color = TextMain, lineHeight = 29.sp,
                    )
                    Spacer(Modifier.height(14.dp))
                    // 只露前几行（桌面 ReviewPage：先露标题 + 前几行）
                    val preview = current.body.lines().take(4).joinToString("\n")
                    Text(preview, fontSize = 14.sp, color = TextBody, lineHeight = 24.sp)
                    if (current.body.lines().size > 4) {
                        Spacer(Modifier.height(10.dp))
                        Text("…… 想不起来了？点「用起来」打开原文看一眼", fontSize = 12.sp, color = TextMuted)
                    }
                }
                Spacer(Modifier.height(14.dp))
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    SecondaryButton("没记住", onClick = {
                        vm.reviewNote(current, remembered = false)
                        doneCount += 1
                        index += 1
                        vm.emitToast("没关系，明天再翻一次")
                    }, modifier = Modifier.weight(1f))
                    SecondaryButton("用起来", onClick = {
                        vm.reviewNote(current, remembered = true)
                        doneCount += 1
                        index += 1
                        onOpenNote(current.id)
                    }, modifier = Modifier.weight(1f))
                    PrimaryButton("记得", onClick = {
                        vm.reviewNote(current, remembered = true)
                        doneCount += 1
                        index += 1
                    }, modifier = Modifier.weight(1f))
                }
                Spacer(Modifier.height(8.dp))
                Text(
                    "「记得」= 间隔拉长，「没记住」= 明天再翻，「用起来」= 打开笔记直接看",
                    fontSize = 10.5.sp, color = TextMuted,
                )
            }
        }
    }
}

/** 闪卡复习：正面提示 → 点一下翻面 → 记得（间隔拉长）/ 忘了（10 分钟后再出现）。 */
@Composable
fun FlashcardReviewScreen(vm: MainViewModel, onClose: () -> Unit) {
    val due by vm.dueCards.collectAsState()
    val cards: List<Flashcard> = remember { due.toList() }
    var index by remember { mutableIntStateOf(0) }
    var showBack by remember { mutableStateOf(false) }
    var done by remember { mutableIntStateOf(0) }
    val current = cards.getOrNull(index)

    Column(Modifier.fillMaxSize().background(Bg)) {
        KTopBar("闪卡复习", "FLASHCARDS", onBack = onClose)
        if (current == null) {
            Column(
                Modifier.fillMaxSize().padding(30.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Center,
            ) {
                Text(
                    if (cards.isEmpty()) "现在没有到期的闪卡" else "闪卡翻完了 · $done 张",
                    fontSize = 18.sp, fontWeight = FontWeight.Bold, color = TextMain,
                )
                Spacer(Modifier.height(10.dp))
                Text(
                    "去笔记详情页点「生成闪卡」，或把工坊待整理条目生成闪卡；记得的间隔会拉长，忘了的 10 分钟后再出现。",
                    fontSize = 13.sp, color = TextMuted, lineHeight = 21.sp, textAlign = TextAlign.Center,
                )
            }
        } else {
            Column(Modifier.fillMaxSize().padding(horizontal = 20.dp, vertical = 12.dp)) {
                Text("第 ${index + 1} / ${cards.size} 张", fontSize = 12.sp, color = TextMuted)
                Spacer(Modifier.height(10.dp))
                Box(
                    Modifier
                        .weight(1f)
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(RadiusCard))
                        .background(Card)
                        .border(1.dp, if (showBack) AccentLine else Hairline, RoundedCornerShape(RadiusCard))
                        .clickable { showBack = !showBack }
                        .padding(22.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(if (showBack) "答案 · 点一下看回问题" else "提示 · 点一下翻面", fontSize = 11.sp, color = TextMuted)
                        Spacer(Modifier.height(12.dp))
                        Text(
                            if (showBack) current.back else current.front,
                            fontSize = if (showBack) 16.sp else 19.sp,
                            color = TextMain,
                            fontWeight = if (showBack) FontWeight.Normal else FontWeight.SemiBold,
                            lineHeight = 27.sp,
                            textAlign = TextAlign.Center,
                        )
                    }
                }
                Spacer(Modifier.height(14.dp))
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    SecondaryButton("忘了 · 10 分钟", onClick = {
                        vm.reviewFlashcard(current, remembered = false)
                        done += 1; index += 1; showBack = false
                    }, modifier = Modifier.weight(1f))
                    PrimaryButton("记得", onClick = {
                        vm.reviewFlashcard(current, remembered = true)
                        done += 1; index += 1; showBack = false
                    }, modifier = Modifier.weight(1f))
                }
            }
        }
    }
}
