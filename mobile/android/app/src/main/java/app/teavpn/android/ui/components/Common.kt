package app.teavpn.android.ui.components

import androidx.compose.animation.core.animateDpAsState
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.*
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.teavpn.android.ui.i18n.tr
import app.teavpn.android.ui.theme.tea

@Composable fun TeaScreen(title: String, subtitle: String = "", content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal=26.dp).padding(top=8.dp,bottom=24.dp)) {
        if (title.isNotBlank()) Text(title, style=MaterialTheme.typography.headlineLarge, color=tea.text)
        if (subtitle.isNotBlank()) { Spacer(Modifier.height(4.dp)); Text(subtitle,fontSize=13.sp,lineHeight=20.sp,color=tea.muted) }
        if (title.isNotBlank() || subtitle.isNotBlank()) Spacer(Modifier.height(28.dp))
        content()
    }
}
@Composable fun Gap(size: Int = 12) { Spacer(Modifier.height(size.dp)) }
@Composable fun SectionLabel(text: String) {
    Text(text,fontSize=11.sp,lineHeight=18.sp,fontWeight=FontWeight.SemiBold,color=tea.muted)
    Gap(10)
}
@Composable fun TeaButton(text: String, modifier: Modifier = Modifier, secondary: Boolean = false,
    outlined: Boolean = false, busy: Boolean = false, enabled: Boolean = true,
    icon: String? = null, onClick: () -> Unit) {
    Button(onClick=onClick, enabled=enabled && !busy,
        modifier=modifier.fillMaxWidth().heightIn(min=56.dp),
        shape=RoundedCornerShape(14.dp), contentPadding=PaddingValues(16.dp),
        border=if(outlined) BorderStroke(1.dp,tea.border) else null,
        colors=ButtonDefaults.buttonColors(
            containerColor=if(outlined) tea.surface else if(secondary) tea.elevated else tea.accent,
            contentColor=if(secondary || outlined) tea.text else tea.onAccent,
            disabledContainerColor=tea.elevated,disabledContentColor=tea.muted)) {
        if (busy) { CircularProgressIndicator(Modifier.size(20.dp),strokeWidth=2.dp,color=tea.muted); Spacer(Modifier.width(12.dp)) }
        if (icon != null) TeaAsset(icon)
        Text(if(text.startsWith("[")) text else "[ $text ]", modifier=Modifier.weight(1f),color=LocalContentColor.current,textAlign=TextAlign.Center,fontSize=15.sp,fontWeight=FontWeight.SemiBold,lineHeight=22.sp)
        if (icon != null) Spacer(Modifier.size(24.dp))
    }
}
@Composable fun TeaTextButton(text: String, danger: Boolean = false, onClick: () -> Unit) {
    TextButton(onClick,modifier=Modifier.fillMaxWidth().heightIn(min=48.dp)) {
        Text(text,color=if(danger) tea.danger else tea.accentText,fontSize=14.sp,fontWeight=FontWeight.SemiBold,textAlign=TextAlign.Center)
    }
}
@Composable fun InfoCard(title: String, body: String, warning: Boolean = false) {
    Column(Modifier.fillMaxWidth().terminalBorder().padding(16.dp),verticalArrangement=Arrangement.spacedBy(6.dp)) {
        Text(title,color=if(warning) tea.warning else tea.text,fontSize=14.sp,fontWeight=FontWeight.SemiBold,lineHeight=20.sp)
        Text(body,color=tea.muted,fontSize=13.sp,lineHeight=20.sp)
    }
}
@Composable fun DemoNote() {
    InfoCard(tr("Демоверсия", "Demo build"),tr("Это макет с работающими экранами. VPN-туннель не создан, ваш трафик не защищён.",
        "An interactive app demo. No VPN tunnel is created; your traffic is not protected."),warning=true)
}

@Composable fun TeaRow(title: String, subtitle: String, icon: String? = null, flag: String? = null,
    selected: Boolean? = null, external: Boolean = false, onClick: (() -> Unit)? = null) {
    var modifier = Modifier.fillMaxWidth().heightIn(min=64.dp).clip(RoundedCornerShape(14.dp)).terminalBorder(selected == true)
    if (onClick != null) modifier = if(selected != null) modifier.selectable(selected,role=Role.RadioButton,onClick=onClick)
        else modifier.clickable(role=Role.Button,onClick=onClick)
    Row(modifier.padding(12.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)) {
        if(icon != null || flag != null) Box(Modifier.defaultMinSize(minWidth=36.dp,minHeight=36.dp),contentAlignment=Alignment.Center) {
            when {
                flag != null -> Text(flag.removePrefix("flag_").uppercase(), color=tea.accentText, fontSize=14.sp, lineHeight=18.sp,
                    maxLines=1, softWrap=false, modifier=Modifier.border(1.dp,tea.border,RoundedCornerShape(4.dp)).padding(4.dp))
                icon == "support_telegram" -> TeaAsset(icon)
                icon != null -> TeaIcon(icon)
            }
        }
        Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(2.dp)) {
            Text(title,fontSize=15.sp,lineHeight=22.sp,fontWeight=FontWeight.SemiBold,color=tea.text)
            if(subtitle.isNotBlank()) Text(subtitle,fontSize=12.sp,lineHeight=18.sp,color=tea.muted)
        }
        when {
            selected != null -> TeaRadio(selected)
            external -> TeaIcon("external",20.dp,tint=tea.muted)
            onClick != null -> TeaIcon("chevron",20.dp,tint=tea.muted)
        }
    }
}
@Composable fun TeaRadio(selected: Boolean) {
    val c=tea
    Box(Modifier.size(22.dp).clip(CircleShape)
        .background(if(selected)c.accent else Color.Transparent)
        .then(if(!selected)Modifier.border(1.5.dp,c.border,CircleShape) else Modifier),contentAlignment=Alignment.Center) {
        if(selected) TeaIcon("check",14.dp,tint=c.onAccent)
    }
}
@Composable fun SwitchRow(title: String, subtitle: String, checked: Boolean, onChange: (Boolean)->Unit) {
    val c=tea
    val offset by animateDpAsState(if(checked)21.dp else 3.dp,label="switch thumb")
    Row(Modifier.fillMaxWidth().heightIn(min=82.dp).clip(RoundedCornerShape(14.dp)).background(c.surface)
        .toggleable(checked,role=Role.Switch,onValueChange=onChange).padding(16.dp),
        verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)) {
        Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(3.dp)) {
            Text(title,fontSize=15.sp,lineHeight=22.sp,fontWeight=FontWeight.SemiBold,color=c.text)
            Text(subtitle,fontSize=12.sp,lineHeight=18.sp,color=c.muted)
        }
        Box(Modifier.size(46.dp,28.dp).clip(CircleShape).border(1.dp,c.accentText,CircleShape).background(if(checked)c.elevated else c.background)) {
            Box(Modifier.offset(x=offset,y=3.dp).size(22.dp).clip(CircleShape).background(if(checked)c.accent else c.muted))
        }
    }
}
@Composable fun TeaField(label: String, value: String, onValue: (String)->Unit, placeholder: String = "",
    password: Boolean = false, error: Boolean = false) {
    var visible by remember { mutableStateOf(false) }
    Column(verticalArrangement=Arrangement.spacedBy(8.dp)) {
        Text(label,fontSize=13.sp,lineHeight=18.sp,color=tea.muted)
        TextField(value=value,onValueChange=onValue,modifier=Modifier.fillMaxWidth().semantics { contentDescription = label },singleLine=true,
            shape=RoundedCornerShape(14.dp),isError=error,
            placeholder={Text(placeholder,color=tea.muted,fontSize=15.sp)},
            textStyle=LocalTextStyle.current.copy(fontSize=15.sp,color=tea.text),
            keyboardOptions=KeyboardOptions(keyboardType=if(password)KeyboardType.Password else KeyboardType.Email,imeAction=ImeAction.Next),
            visualTransformation=if(password && !visible)PasswordVisualTransformation() else VisualTransformation.None,
            trailingIcon=if(password) {{IconButton(onClick={visible=!visible}) {
                TeaIcon("eye",20.dp,tea.muted, tr("Показать или скрыть пароль","Show or hide password"))
            }}} else null,
            colors=TextFieldDefaults.colors(focusedContainerColor=tea.surface,unfocusedContainerColor=tea.surface,errorContainerColor=tea.surface,
                focusedIndicatorColor=Color.Transparent,unfocusedIndicatorColor=Color.Transparent,errorIndicatorColor=tea.danger,cursorColor=tea.accentText))
    }
}
@Composable fun ConfirmDialog(title: String, text: String, confirm: String, onConfirm: ()->Unit, onDismiss: ()->Unit) {
    AlertDialog(onDismissRequest=onDismiss,shape=RoundedCornerShape(16.dp),containerColor=tea.surface,
        title={Text(title,color=tea.text,fontWeight=FontWeight.Bold)},text={Text(text,color=tea.muted)},
        confirmButton={TextButton(onConfirm){Text(confirm,color=tea.accentText)}},
        dismissButton={TextButton(onDismiss){Text(tr("Отмена","Cancel"),color=tea.muted)}})
}
