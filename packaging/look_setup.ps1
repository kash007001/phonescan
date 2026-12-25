# 打开安装包，把前几个画面拍下来（只在 GitHub 测试机上用）
param([string]$Setup, [string]$Out)
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
function Shot($name) {
  $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
  $i = New-Object System.Drawing.Bitmap $b.Width, $b.Height
  [System.Drawing.Graphics]::FromImage($i).CopyFromScreen(0, 0, 0, 0, $i.Size)
  $i.Save("$Out\$name.png")
}
foreach ($k in '{HOME}', '{END}') {  # 两种语言各看一遍
  $p = Start-Process $Setup -PassThru
  Start-Sleep 5; [System.Windows.Forms.SendKeys]::SendWait($k); Start-Sleep 1; Shot "lang$($k.Length)"
  [System.Windows.Forms.SendKeys]::SendWait('{ENTER}'); Start-Sleep 3; Shot "welcome$($k.Length)"
  Stop-Process -Id $p.Id -Force; Start-Sleep 1
}
