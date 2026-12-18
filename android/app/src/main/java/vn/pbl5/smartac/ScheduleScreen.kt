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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TimePicker
import androidx.compose.material3.TimePickerDefaults
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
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
import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

private val DAY_SHORT = listOf("T2", "T3", "T4", "T5", "T6", "T7", "CN")

/** "Lan toi 22:00 hom nay" / "ngay mai" / "thu 2 14/12". */
fun nextRunText(ts: Double?): String? {
    ts ?: return null
    val zone = ZoneId.systemDefault()
    val t = java.time.Instant.ofEpochSecond(ts.toLong()).atZone(zone)
    val today = LocalDate.now(zone)
    val hm = t.format(DateTimeFormatter.ofPattern("HH:mm"))
    return when (t.toLocalDate()) {
        today -> "$hm hôm nay"
        today.plusDays(1) -> "$hm ngày mai"
        else -> "$hm ${DAY_SHORT[t.dayOfWeek.value - 1]} ${t.format(DateTimeFormatter.ofPattern("dd/MM"))}"
    }
}

// ------------------------------------------------------------------ danh sach
@Composable
fun SchedulesScreen(vm: AppViewModel, onBack: () -> Unit, onNew: () -> Unit) {
    BackHandler(onBack = onBack)
    val p = LocalPalette.current
    val me = vm.me
    var toDelete by remember { mutableStateOf<Schedule?>(null) }
    Page {
        TopBar("Hẹn giờ", subtitle = "Pi chạy lịch kể cả khi điện thoại tắt", onBack = onBack)
        if (vm.schedules.isEmpty()) {
            Panel {
                Text("Chưa có hẹn giờ nào", style = MaterialTheme.typography.titleSmall)
                Hint("Ví dụ: tắt sau 2 giờ, bật lúc 17:30 trước khi về, đặt 27° lúc 22:00 mỗi tối thứ 2 đến thứ 6.")
            }
        }
        vm.schedules.forEach { s ->
            val mine = me?.role == "admin" || (me?.canControl == true && s.createdBy == me.username)
            Panel(radius = 20.dp, onClick = if (mine) ({ toDelete = s }) else null) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(s.summary, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold,
                            color = if (s.enabled) p.ink else p.muted)
                        Hint(s.whenText)
                    }
                    if (mine && (s.kind == "repeat" || s.enabled)) {
                        Switch(checked = s.enabled, onCheckedChange = { vm.setScheduleEnabled(s, it) },
                            colors = SwitchDefaults.colors(checkedTrackColor = p.blue, checkedThumbColor = Color.White,
                                uncheckedTrackColor = p.track, uncheckedBorderColor = p.line))
                    }
                }
                val next = nextRunText(s.nextRunTs)
                when {
                    s.waitingRetry -> Hint("Đang chờ để chạy: ${s.lastDetail ?: ""}", color = p.orangeText)
                    next != null -> Hint("Lần tới: $next", color = p.blueStroke)
                }
                val last = when (s.lastStatus) {
                    "done" -> "Lần trước: đã gửi lệnh"
                    "failed" -> "Lần trước: không chạy được. ${s.lastDetail ?: ""}"
                    "missed" -> "Lần trước: bị bỏ qua vì Pi không chạy lúc đến giờ"
                    "skipped" -> "Lần trước: bỏ qua. ${s.lastDetail ?: ""}"
                    else -> null
                }
                last?.let { Hint(it, color = if (s.lastStatus == "failed" || s.lastStatus == "missed") p.orangeText else p.ink2) }
            }
        }
        vm.notice?.let { Hint(it) }
        if (me?.canControl == true) {
            PrimaryButton("Thêm hẹn giờ", onNew, Modifier.fillMaxWidth())
        } else {
            Hint("Tài khoản khách chỉ xem được hẹn giờ.")
        }
        Hint("Đến giờ, lệnh vẫn đi qua Safety Layer: nếu máy nén vừa tắt, Pi chờ đủ 3 phút rồi mới bật; " +
            "quá 10 phút không chạy được thì báo cho bạn.")
    }
    toDelete?.let { s ->
        AlertDialog(
            onDismissRequest = { toDelete = null },
            title = { Text("Xóa hẹn giờ?") },
            text = { Text("${s.summary}, ${s.whenText}") },
            confirmButton = { TextButton(onClick = { vm.deleteSchedule(s); toDelete = null }) { Text("Xóa", color = p.orangeText) } },
            dismissButton = { TextButton(onClick = { toDelete = null }) { Text("Thôi") } },
        )
    }
}

// ------------------------------------------------------------------ tao moi
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun NewScheduleScreen(vm: AppViewModel, onBack: () -> Unit) {
    BackHandler(onBack = onBack)
    val p = LocalPalette.current
    var kind by remember { mutableStateOf("once") }            // once / countdown / repeat
    val now = LocalTime.now()
    val timeState = rememberTimePickerState(initialHour = (now.hour + 1) % 24, initialMinute = 0, is24Hour = true)
    var minutes by remember { mutableIntStateOf(120) }
    var days by remember { mutableStateOf(setOf(0, 1, 2, 3, 4)) }
    var act by remember { mutableStateOf("on") }               // on / off / change
    var mode by remember { mutableStateOf<String?>("cool") }
    var tempKind by remember { mutableStateOf("set") }         // keep / set / step
    var temp by remember { mutableIntStateOf(26) }
    var delta by remember { mutableIntStateOf(1) }
    var fan by remember { mutableStateOf<String?>(null) }
    var error by remember { mutableStateOf<String?>(null) }

    Page {
        TopBar("Thêm hẹn giờ", onBack = onBack)
        SectionTitle("Khi nào")
        Segmented(listOf("once" to "Một lần", "countdown" to "Đếm ngược", "repeat" to "Lặp lại"), kind) { kind = it }
        when (kind) {
            "countdown" -> {
                val opts = listOf(15, 30, 60, 90, 120, 180, 240, 360, 480)
                opts.chunked(3).forEach { row ->
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        row.forEach { m ->
                            Chip(if (m < 60) "$m phút" else if (m % 60 == 0) "${m / 60} giờ" else "${m / 60} giờ ${m % 60}",
                                m == minutes, Modifier.weight(1f)) { minutes = m }
                        }
                    }
                }
            }
            else -> {
                Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
                    TimePicker(state = timeState, colors = TimePickerDefaults.colors(
                        clockDialColor = p.track, selectorColor = p.blue, timeSelectorSelectedContainerColor = p.blueTint,
                        timeSelectorSelectedContentColor = p.blueStroke, timeSelectorUnselectedContainerColor = p.track,
                        timeSelectorUnselectedContentColor = p.ink, clockDialSelectedContentColor = Color.White,
                        clockDialUnselectedContentColor = p.ink))
                }
                if (kind == "once") {
                    val pick = LocalTime.of(timeState.hour, timeState.minute)
                    Hint(if (pick.isAfter(LocalTime.now())) "Hôm nay lúc %02d:%02d".format(timeState.hour, timeState.minute)
                         else "Ngày mai lúc %02d:%02d".format(timeState.hour, timeState.minute), center = true)
                } else {
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        DAY_SHORT.forEachIndexed { i, d ->
                            Chip(d, i in days, Modifier.weight(1f)) { days = if (i in days) days - i else days + i }
                        }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        QuietButton("Mỗi ngày", { days = (0..6).toSet() })
                        QuietButton("Thứ 2–6", { days = (0..4).toSet() })
                        QuietButton("Cuối tuần", { days = setOf(5, 6) })
                    }
                }
            }
        }

        SectionTitle("Làm gì")
        Segmented(listOf("on" to "Bật", "off" to "Tắt", "change" to "Đổi cài đặt"), act) {
            act = it
            if (it == "change") { mode = null; tempKind = "step" } else if (it == "on") { mode = mode ?: "cool"; if (tempKind == "keep") tempKind = "set" }
        }
        if (act != "off") {
            Hint("Chế độ")
            val modes = listOf<Pair<String?, String>>(null to "Giữ nguyên", "cool" to "Mát", "dry" to "Khô", "fan" to "Quạt", "auto" to "Tự động")
            modes.chunked(3).forEach { row ->
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    row.forEach { (id, label) -> Chip(label, mode == id, Modifier.weight(1f)) { mode = id } }
                    repeat(3 - row.size) { Box(Modifier.weight(1f)) }
                }
            }
            Hint("Nhiệt độ")
            Segmented(listOf("keep" to "Giữ nguyên", "set" to "Đặt", "step" to "Tăng / giảm"), tempKind) { tempKind = it }
            when (tempKind) {
                "set" -> Stepper("$temp°", { if (temp > 16) temp-- }, { if (temp < 30) temp++ })
                "step" -> Stepper(if (delta > 0) "Tăng $delta°" else "Giảm ${-delta}°",
                    { delta = if (delta - 1 == 0) -1 else (delta - 1).coerceAtLeast(-5) },
                    { delta = if (delta + 1 == 0) 1 else (delta + 1).coerceAtMost(5) })
            }
            Hint("Quạt")
            val fans = listOf<Pair<String?, String>>(null to "Giữ nguyên", "auto" to "Tự động", "low" to "Thấp", "mid" to "Vừa", "high" to "Cao")
            fans.chunked(3).forEach { row ->
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    row.forEach { (id, label) -> Chip(label, fan == id, Modifier.weight(1f)) { fan = id } }
                    repeat(3 - row.size) { Box(Modifier.weight(1f)) }
                }
            }
            if (act == "change") Hint("Nếu đến giờ mà điều hòa đang tắt, lịch sẽ bỏ qua (không tự bật).")
        }
        error?.let { Hint(it, color = p.orangeText) }
        vm.notice?.let { Hint(it) }
        PrimaryButton("Lưu hẹn giờ", {
            val action = JSONObject()
            when (act) {
                "off" -> action.put("power", "off")
                else -> {
                    if (act == "on") action.put("power", "on")
                    mode?.let { action.put("mode", it) }
                    if (tempKind == "set") action.put("temp", temp)
                    if (tempKind == "step") action.put("temp_delta", delta)
                    fan?.let { action.put("fan", it) }
                }
            }
            val body = JSONObject().put("action", action)
            error = null
            when (kind) {
                "countdown" -> body.put("kind", "once").put("in_minutes", minutes)
                "once" -> {
                    val zone = ZoneId.systemDefault()
                    val t = LocalTime.of(timeState.hour, timeState.minute)
                    var at = LocalDateTime.of(LocalDate.now(zone), t)
                    if (!at.isAfter(LocalDateTime.now(zone))) at = at.plusDays(1)
                    body.put("kind", "once").put("at", at.atZone(zone).toEpochSecond())
                }
                else -> {
                    if (days.isEmpty()) error = "Chọn ít nhất một ngày."
                    body.put("kind", "repeat").put("time", "%02d:%02d".format(timeState.hour, timeState.minute))
                        .put("days", JSONArray(days.sorted()))
                }
            }
            if (act == "change" && action.length() == 0) error = "Chọn ít nhất một thay đổi."
            if (error == null) vm.addSchedule(body, onBack)
        }, Modifier.fillMaxWidth(), enabled = !vm.busy, height = 56.dp)
    }
}

@Composable
private fun Chip(label: String, selected: Boolean, modifier: Modifier, onClick: () -> Unit) {
    val p = LocalPalette.current
    val shape = RoundedCornerShape(14.dp)
    Box(
        modifier.height(44.dp).clip(shape).background(if (selected) p.blueTint else p.surface)
            .border(1.dp, if (selected) p.blueStroke else p.line, shape)
            .clickable(role = Role.Checkbox, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Text(label, style = MaterialTheme.typography.labelMedium, color = if (selected) p.blueStroke else p.ink,
            textAlign = TextAlign.Center, maxLines = 1)
    }
}

@Composable
private fun Stepper(text: String, minus: () -> Unit, plus: () -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        RoundIconButton(Icons.Minus, "Giảm", minus, 48.dp)
        Text(text, style = MaterialTheme.typography.headlineMedium, textAlign = TextAlign.Center, modifier = Modifier.weight(1f))
        RoundIconButton(Icons.Plus, "Tăng", plus, 48.dp)
    }
}

/** Dong "Hen gio" tren man hinh dieu khien phong. */
@Composable
fun ScheduleEntry(vm: AppViewModel, open: () -> Unit) {
    val p = LocalPalette.current
    val active = vm.schedules.filter { it.enabled }
    val next = active.mapNotNull { it.nextRunTs?.let { t -> t to it } }.minByOrNull { it.first }
    Panel(radius = 18.dp, onClick = open) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Box(Modifier.size(40.dp).clip(RoundedCornerShape(12.dp)).background(p.blueTint), contentAlignment = Alignment.Center) {
                Icon(Icons.Clock, contentDescription = null, tint = p.blueStroke, modifier = Modifier.size(20.dp))
            }
            Column(Modifier.weight(1f)) {
                Text("Hẹn giờ", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
                Hint(next?.let { "${it.second.summary}, ${nextRunText(it.first)}" }
                    ?: if (active.isEmpty()) "Chưa có hẹn giờ nào" else "${active.size} hẹn giờ đang bật")
            }
            Icon(Icons.Chevron, contentDescription = null, tint = p.muted, modifier = Modifier.size(18.dp))
        }
    }
}
