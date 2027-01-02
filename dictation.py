"""Local, opt-in speech input. No network recognizer and no audio files."""
import os
from pathlib import Path
import subprocess
import threading

LOCK=threading.Lock()
SCRIPT=r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech
$info = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() | Where-Object { $_.Culture.Name -eq 'zh-CN' } | Select-Object -First 1
if (-not $info) { exit 3 }
$engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new($info)
$buffer = [System.IO.MemoryStream]::new()
try {
  [Console]::OpenStandardInput().CopyTo($buffer)
  $buffer.Position = 0
  $audio = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,16,1)
  $engine.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
  $engine.SetInputToAudioStream($buffer,$audio)
  $engine.InitialSilenceTimeout = [TimeSpan]::FromSeconds(10)
  $engine.EndSilenceTimeout = [TimeSpan]::FromSeconds(1)
  $parts = @()
  for ($i=0; $i -lt 32; $i++) {
    try { $part = $engine.Recognize() }
    catch [System.InvalidOperationException] { if ($parts.Count -gt 0) { break } else { throw } }
    if ($null -eq $part) { break }
    if ($part.Text) { $parts += $part.Text }
  }
  [Console]::Write(($parts -join '，'))
} finally {
  $engine.Dispose()
  $buffer.Dispose()
}
"""

def recognize(raw):
    if os.name!='nt':
        raise ValueError('本机未安装 Windows 中文语音识别，请使用系统听写或键盘。')
    if not 6400<=len(raw)<=16000*2*61 or len(raw)%2:
        raise ValueError('请录制 0.2 至 60 秒的语音。')
    if not LOCK.acquire(blocking=False):
        raise ValueError('上一条语音正在识别，请稍后重试。')
    try:
        shell=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
        proc=subprocess.run([str(shell),'-NoLogo','-NoProfile','-NonInteractive','-Command',SCRIPT],
            input=raw,capture_output=True,timeout=85,creationflags=subprocess.CREATE_NO_WINDOW)
        if proc.returncode:
            raise ValueError('本机中文识别不可用。可点输入框后按 Win + H 使用系统听写或直接打字。')
        text=proc.stdout.decode('utf-8-sig').strip()
        if not text:raise ValueError('没有听清，请靠近麦克风再说一次，或直接打字。')
        return {'text':text[:2000]}
    except (OSError,subprocess.TimeoutExpired):
        raise ValueError('本机语音识别没有响应，请稍后重试或改用键盘。') from None
    finally:
        LOCK.release()
