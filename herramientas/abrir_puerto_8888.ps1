# Abre en el firewall de Windows el puerto UDP 8888, por donde la ESP32 habla con el agente micro-ROS.
# Necesita permisos de administrador: poner_en_marcha.sh lo lanza con "Ejecutar como administrador"
# (Windows muestra la ventana de confirmación). A mano: clic derecho en PowerShell > Ejecutar como administrador.
$ErrorActionPreference = "Stop"
$nombre = "ESP32 carrito micro-ROS (UDP 8888)"

$regla = Get-NetFirewallRule -DisplayName $nombre -ErrorAction SilentlyContinue
if ($regla -and $regla.Enabled -eq "True" -and $regla.Direction -eq "Inbound" -and $regla.Action -eq "Allow") {
    Write-Host "La regla ya existe y está activa: no hay nada que hacer."
    Start-Sleep -Seconds 2
    exit 0
}

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Write-Host "Esta PowerShell no es de administrador. Abre una con clic derecho > Ejecutar como administrador y repite."
    exit 1
}

try {
    if ($regla) {
        Set-NetFirewallRule -DisplayName $nombre -Enabled True -Direction Inbound -Action Allow -Profile Any
        Write-Host "La regla existía apagada o distinta; quedó activa."
    } else {
        New-NetFirewallRule -DisplayName $nombre -Direction Inbound -Protocol UDP -LocalPort 8888 `
            -Action Allow -Profile Any | Out-Null
        Write-Host "Regla creada: entrada UDP 8888 permitida en redes privadas y públicas."
    }
} catch {
    Write-Host "No se pudo crear o activar la regla: $($_.Exception.Message)"
    exit 1
}
Start-Sleep -Seconds 2
