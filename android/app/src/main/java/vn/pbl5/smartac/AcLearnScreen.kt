package vn.pbl5.smartac

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp

private val LEARN_MODES = listOf("cool" to "Mát", "dry" to "Khô", "fan" to "Quạt", "auto" to "Tự động")

/** "off" -> "Tắt", "cool-26-auto" -> "Mát 26°" */
fun acKeyLabel(key: String): String {
    if (key == "off") return "Tắt"
    val parts = key.split("-")
    val mode = LEARN_MODES.firstOrNull { it.first == parts[0] }?.second ?: parts[0]
    return "$mode ${parts.getOrNull(1) ?: ""}°"
}

/**
 * Hoc dieu hoa tu remote goc, lan luot tung trang thai (ADR 0013).
 * Dung cho dieu hoa ma khong giao thuc nao trong thu vien khop (vd. Casper).
 */
@Composable
fun AcLearnScreen(vm: AppViewModel, onBack: () -> Unit) {
    BackHandler(onBack = onBack)
    val p = LocalPalette.current
    LaunchedEffect(Unit) { vm.loadAcCodes() }
    val codes = vm.acCodes
    val learned = codes?.keys ?: emptySet()
    var modes by remember { mutableStateOf(setOf("cool")) }
    val steps = listOf("off") + LEARN_MODES.filter { it.first in modes }.flatMap { (m, _) -> (16..30).map { "$m-$it-auto" } }
    var picked by remember { mutableStateOf<String?>(null) }
    val current = picked ?: steps.firstOrNull { it !in learned }
    var confirmClear by remember { mutableStateOf(false) }

    Page {
        TopBar("Học điều hòa từ remote", subtitle = "Cho máy không giao thức nào khớp (vd. Casper)", onBack = onBack)
        Panel {
            Text("Cách học", style = MaterialTheme.typography.titleSmall)
            Hint("Mỗi bước: bấm Học, rồi trong 20 giây bấm remote sao cho màn hình remote hiện ĐÚNG trạng thái của bước đó (quạt để Tự động). " +
                "Ví dụ bước \"Mát 17°\": remote đang Mát 16° thì bấm ▲ một lần. Chĩa remote thẳng vào node.")
        }
        SectionTitle("Chế độ cần học")
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            LEARN_MODES.forEach { (id, label) ->
                StepChip(label, id in modes, Modifier.weight(1f)) {
                    modes = if (id in modes) modes - id else modes + id
                    picked = null
                }
            }
        }
        val done = steps.count { it in learned }
        Hint("Đã học $done / ${steps.size} trạng thái")

        if (current != null) {
            Panel(border = p.blueStroke) {
                Hint("Bước hiện tại", center = true)
                Text(acKeyLabel(current), style = MaterialTheme.typography.headlineMedium, textAlign = TextAlign.Center,
                    modifier = Modifier.fillMaxWidth())
                if (current in learned) Hint("Đã học, bấm Học để học lại", center = true)
                val listening = vm.acLearning == current
                PrimaryButton(if (listening) "Đang nghe remote… bấm remote ngay" else "Học", {
                    vm.learnAcCode(current) { picked = null }
                }, Modifier.fillMaxWidth(), enabled = vm.acLearning == null, height = 56.dp)
                val next = steps.dropWhile { it != current }.drop(1).firstOrNull { it !in learned }
                if (next != null && vm.acLearning == null) {
                    QuietButton("Bỏ qua, sang ${acKeyLabel(next)}", { picked = next })
                }
            }
        } else {
            Panel { Text("Đã học đủ các trạng thái đã chọn", style = MaterialTheme.typography.titleSmall) }
        }
        vm.notice?.let { Hint(it) }

        SectionTitle("Các trạng thái")
        steps.chunked(4).forEach { row ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                row.forEach { k ->
                    StepChip((if (k in learned) "✓ " else "") + acKeyLabel(k), k == current, Modifier.weight(1f)) { picked = k }
                }
                repeat(4 - row.size) { Box(Modifier.weight(1f)) }
            }
        }

        Panel(radius = 20.dp) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Điều khiển bằng mã đã học", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
                    Hint("Lệnh vẫn qua Safety Layer. Trạng thái chưa học sẽ bị từ chối.")
                }
                Switch(checked = codes?.enabled == true, onCheckedChange = { vm.setAcCodesMode(it) },
                    enabled = !vm.busy && learned.isNotEmpty(),
                    colors = SwitchDefaults.colors(checkedTrackColor = p.blue, checkedThumbColor = Color.White,
                        uncheckedTrackColor = p.track, uncheckedBorderColor = p.line))
            }
        }
        if (learned.isNotEmpty()) QuietButton("Xóa toàn bộ bảng mã", { confirmClear = true })
    }
    if (confirmClear) {
        AlertDialog(
            onDismissRequest = { confirmClear = false },
            title = { Text("Xóa bảng mã?") },
            text = { Text("Xóa ${learned.size} trạng thái đã học và quay về dùng giao thức.") },
            confirmButton = { TextButton(onClick = { vm.clearAcCodes(); confirmClear = false }) { Text("Xóa", color = p.orangeText) } },
            dismissButton = { TextButton(onClick = { confirmClear = false }) { Text("Thôi") } },
        )
    }
}

@Composable
private fun StepChip(label: String, selected: Boolean, modifier: Modifier, onClick: () -> Unit) {
    val p = LocalPalette.current
    val shape = RoundedCornerShape(12.dp)
    Box(
        modifier.height(40.dp).clip(shape).background(if (selected) p.blueTint else p.surface)
            .border(1.dp, if (selected) p.blueStroke else p.line, shape)
            .clickable(role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Text(label, style = MaterialTheme.typography.labelMedium, color = if (selected) p.blueStroke else p.ink, maxLines = 1)
    }
}
