package vn.pbl5.smartac

import androidx.activity.compose.BackHandler
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp

/** Loai thiet bi (khop voi gateway/remotes.py KINDS) -> ten va bieu tuong. */
val REMOTE_KINDS = listOf(
    "tv" to "TV", "fan" to "Quạt", "speaker" to "Loa", "light" to "Đèn",
    "box" to "Đầu thu", "projector" to "Máy chiếu", "other" to "Khác",
)

fun kindIcon(kind: String): ImageVector = when (kind) {
    "tv", "projector" -> Icons.Tv
    "fan" -> Icons.Fan
    "speaker" -> Icons.Speaker
    "light" -> Icons.Bulb
    "box" -> Icons.Box
    else -> Icons.Remote
}

/** Muc "Thiet bi khac" tren tab Nha. */
@Composable
fun OtherDevices(vm: AppViewModel, open: (Int) -> Unit) {
    val p = LocalPalette.current
    val admin = vm.me?.role == "admin"
    var adding by remember { mutableStateOf(false) }
    if (vm.remotes.isEmpty() && !admin) return
    SectionTitle("Thiết bị khác")
    Panel(padding = PaddingValues(0.dp)) {
        vm.remotes.forEachIndexed { i, r ->
            if (i > 0) Divider()
            SettingRow(kindIcon(r.kind), p.track, p.ink, r.name,
                if (r.buttons.isEmpty()) "Chưa học nút nào" else "${r.buttons.size} nút") { open(r.id) }
        }
        if (vm.remotes.isEmpty()) {
            Hint("Điều khiển TV, quạt, loa… bằng remote hồng ngoại: node học lệnh từ remote gốc rồi phát lại.",
                modifier = Modifier.padding(16.dp))
        }
        if (admin) {
            if (vm.remotes.isNotEmpty()) Divider()
            Row(
                Modifier.fillMaxWidth().height(56.dp).clickable(role = Role.Button) { adding = true }.padding(horizontal = 16.dp),
                verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Icon(Icons.Plus, contentDescription = null, tint = p.blueStroke, modifier = Modifier.size(20.dp))
                Text("Thêm thiết bị", style = MaterialTheme.typography.labelLarge, color = p.blueStroke)
            }
        }
    }
    if (adding) AddRemoteDialog(close = { adding = false }) { name, kind ->
        adding = false
        vm.addRemote(name, kind, open)
    }
}

@Composable
private fun AddRemoteDialog(close: () -> Unit, create: (String, String) -> Unit) {
    var name by remember { mutableStateOf("") }
    var kind by remember { mutableStateOf("tv") }
    AlertDialog(
        onDismissRequest = close,
        title = { Text("Thêm thiết bị") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                KindPicker(kind) { kind = it }
                OutlinedTextField(name, { name = it }, label = { Text("Tên, ví dụ TV phòng khách") }, singleLine = true,
                    colors = fieldColors(), modifier = Modifier.fillMaxWidth())
            }
        },
        confirmButton = {
            TextButton(onClick = { create(name.trim(), kind) }, enabled = name.isNotBlank()) { Text("Thêm") }
        },
        dismissButton = { TextButton(onClick = close) { Text("Thôi") } },
    )
}

@Composable
private fun KindPicker(selected: String, pick: (String) -> Unit) {
    val p = LocalPalette.current
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        REMOTE_KINDS.chunked(4).forEach { row ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                row.forEach { (id, label) ->
                    val sel = id == selected
                    val shape = RoundedCornerShape(14.dp)
                    Column(
                        Modifier.weight(1f).height(64.dp).clip(shape).background(if (sel) p.blueTint else p.surface)
                            .border(1.dp, if (sel) p.blueStroke else p.line, shape)
                            .clickable(role = Role.RadioButton) { pick(id) },
                        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center,
                    ) {
                        Icon(kindIcon(id), contentDescription = null, tint = if (sel) p.blueStroke else p.ink2,
                            modifier = Modifier.size(20.dp))
                        Text(label, style = MaterialTheme.typography.labelSmall, maxLines = 1)
                    }
                }
                repeat(4 - row.size) { Box(Modifier.weight(1f)) }
            }
        }
    }
}

// ------------------------------------------------------------------ man hinh mot thiet bi
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun RemoteScreen(vm: AppViewModel, remoteId: Int, onBack: () -> Unit) {
    BackHandler(onBack = onBack)
    val p = LocalPalette.current
    val r = vm.remotes.firstOrNull { it.id == remoteId }
    val admin = vm.me?.role == "admin"
    val canPress = vm.me?.canControl == true && vm.room?.online == true
    var naming by remember { mutableStateOf(false) }          // hoi ten nut truoc khi hoc
    var editing by remember { mutableStateOf<RemoteButton?>(null) }
    var menu by remember { mutableStateOf(false) }
    Page {
        TopBar(r?.name ?: "Thiết bị", subtitle = r?.let { REMOTE_KINDS.toMap()[it.kind] }, onBack = onBack)
        val learning = r != null && vm.learningRemote == r.id
        if (r == null) {
            Hint("Thiết bị này không còn nữa.")
        } else if (learning) {
            Listening()
        } else if (r.buttons.isEmpty()) {
            Panel {
                Text("Chưa có nút nào", style = MaterialTheme.typography.titleSmall)
                Hint(if (admin) "Bấm “Học nút mới”, đặt tên nút (ví dụ Nguồn), rồi chĩa remote của thiết bị vào node và bấm đúng nút đó."
                     else "Quản trị viên cần học các nút từ remote gốc trước.")
            }
        } else {
            r.buttons.chunked(3).forEach { row ->
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    row.forEach { b ->
                        val shape = RoundedCornerShape(20.dp)
                        Box(
                            Modifier.weight(1f).height(84.dp).clip(shape).background(p.surface).border(1.dp, p.line, shape)
                                .combinedClickable(
                                    enabled = canPress || admin,
                                    role = Role.Button,
                                    onClick = { if (canPress) vm.pressButton(b) },
                                    onLongClick = if (admin) ({ editing = b }) else null,
                                ).padding(8.dp),
                            contentAlignment = Alignment.Center,
                        ) {
                            Text(b.name, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold,
                                textAlign = TextAlign.Center, maxLines = 2,
                                color = if (canPress) p.ink else p.muted)
                        }
                    }
                    repeat(3 - row.size) { Box(Modifier.weight(1f)) }
                }
            }
            Hint(if (vm.room?.online == false) "Node đang mất kết nối nên chưa phát lệnh được."
                 else "App chỉ biết node đã phát lệnh, không biết thiết bị đã làm theo hay chưa." +
                     if (admin) " Giữ một nút để đổi tên hoặc xóa." else "")
        }
        vm.notice?.let { Hint(it) }
        if (r != null && admin && !learning) {
            PrimaryButton("Học nút mới", { naming = true }, Modifier.fillMaxWidth(),
                enabled = vm.room?.online == true && vm.learningRemote == null)
            QuietButton("Đổi tên hoặc xóa thiết bị", { menu = true }, color = p.ink2)
        }
    }

    if (naming && r != null) NameDialog("Học nút mới", "Tên nút, ví dụ Nguồn", "", "Bắt đầu nghe",
        close = { naming = false }) { name ->
        naming = false
        vm.learnButton(r, name)
    }
    editing?.let { b ->
        var ask by remember(b.id) { mutableStateOf(false) }
        if (!ask) NameDialog("Nút “${b.name}”", "Tên nút", b.name, "Lưu", close = { editing = null },
            extra = { TextButton(onClick = { ask = true }) { Text("Xóa nút", color = p.orangeText) } }) { name ->
            editing = null
            vm.renameButton(b, name)
        } else AlertDialog(
            onDismissRequest = { editing = null },
            title = { Text("Xóa nút “${b.name}”?") },
            confirmButton = { TextButton(onClick = { editing = null; vm.deleteButton(b) }) { Text("Xóa") } },
            dismissButton = { TextButton(onClick = { editing = null }) { Text("Thôi") } },
        )
    }
    if (menu && r != null) {
        var ask by remember { mutableStateOf(false) }
        if (!ask) NameDialog("Thiết bị", "Tên thiết bị", r.name, "Lưu", close = { menu = false },
            extra = { TextButton(onClick = { ask = true }) { Text("Xóa thiết bị", color = p.orangeText) } }) { name ->
            menu = false
            vm.renameRemote(r, name)
        } else AlertDialog(
            onDismissRequest = { menu = false },
            title = { Text("Xóa ${r.name}?") },
            text = { Text("Mọi nút đã học của thiết bị này sẽ bị xóa.") },
            confirmButton = { TextButton(onClick = { menu = false; onBack(); vm.deleteRemote(r) }) { Text("Xóa") } },
            dismissButton = { TextButton(onClick = { menu = false }) { Text("Thôi") } },
        )
    }
}

@Composable
private fun NameDialog(title: String, label: String, initial: String, action: String, close: () -> Unit,
                       extra: (@Composable () -> Unit)? = null, done: (String) -> Unit) {
    var name by remember { mutableStateOf(initial) }
    AlertDialog(
        onDismissRequest = close,
        title = { Text(title) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(name, { name = it }, label = { Text(label) }, singleLine = true, colors = fieldColors(),
                    modifier = Modifier.fillMaxWidth())
                extra?.invoke()
            }
        },
        confirmButton = { TextButton(onClick = { done(name.trim()) }, enabled = name.isNotBlank()) { Text(action) } },
        dismissButton = { TextButton(onClick = close) { Text("Thôi") } },
    )
}

@Composable
private fun Listening() {
    val p = LocalPalette.current
    val t = rememberInfiniteTransition(label = "nghe")
    val pulse by t.animateFloat(0.6f, 1.2f, infiniteRepeatable(tween(2200), RepeatMode.Restart), label = "song")
    Panel(border = p.blueStroke) {
        Box(Modifier.fillMaxWidth().padding(vertical = 8.dp), contentAlignment = Alignment.Center) {
            Box(Modifier.size(140.dp).scale(pulse).clip(CircleShape)
                .background(p.blueTint.copy(alpha = (1.25f - pulse).coerceIn(0f, 0.8f))))
            Box(Modifier.size(84.dp).clip(CircleShape).background(p.surface).border(1.dp, p.line, CircleShape),
                contentAlignment = Alignment.Center) {
                Icon(Icons.Remote, contentDescription = null, tint = p.blueStroke, modifier = Modifier.size(36.dp))
            }
        }
        Text("Đang nghe remote…", style = MaterialTheme.typography.titleSmall, modifier = Modifier.fillMaxWidth(),
            textAlign = TextAlign.Center)
        Hint("Chĩa remote của thiết bị vào node và bấm nút một lần. Node chờ tối đa 15 giây.", center = true)
    }
}
