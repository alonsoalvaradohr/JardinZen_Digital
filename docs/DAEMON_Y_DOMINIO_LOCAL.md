# Auto-arranque del Visor JardinZen y Dominio Local

Este documento detalla la arquitectura, configuración, verificación y reversión (rollback) del servicio en segundo plano (daemon) y resolución de dominio local para el visor web de JardinZen Digital.

---

## 1. Arquitectura y Desacoplamiento

El sistema JardinZen cuenta con dos componentes en segundo plano que operan de forma **completamente independiente**:

| Componente | Tarea Programada | Frecuencia / Desencadenador | Propósito | Límites de Seguridad |
|---|---|---|---|---|
| **Jardinero** | `JardinZen_Jardinero` | Cada 60 minutos (recurrente) | Procesa `00_MACETA` físicas, clasifica y mueve archivos con SHA-256. | No toca el visor. No levanta servidores web. |
| **Visor Web** | `JardinZen_Visor` | Al iniciar sesión (`AtLogOn`) | Expone el panel de gobernanza, búsqueda local y estado del sistema en puerto 8765. | **Solo lectura**, una sola instancia, loopback `127.0.0.1`, sin abrir ventanas de navegador ni mover archivos. |

### Características del Daemon `JardinZen_Visor`
1. **Instancia única garantizada:** El listener HTTP reserva `127.0.0.1:8765`. Además, los scripts `visor_daemon.py` y `ABRIR_JARDIN.ps1` detectan instancias existentes activas con health-check y evitan levantar duplicados (`MultipleInstances = IgnoreNew`).
2. **Sin interacción de UI prematura:** La tarea de logon arranca oculta (`WindowStyle Hidden` / `RunLevel Limited`). **No abre navegadores** al arrancar Windows; el usuario abre el navegador cuando lo desea usando `ABRIR_JARDIN.cmd`.
3. **Registro de logs segregado:**
   - Salida estándar: `%LOCALAPPDATA%\JardinZen\logs\visor.stdout.log`
   - Salida de errores: `%LOCALAPPDATA%\JardinZen\logs\visor.stderr.log`
   - Registro de ciclo de vida: `%LOCALAPPDATA%\JardinZen\logs\daemon.log`

---

## 2. Dominio Local y Resolución de Nombres

### Política de Nombres (RFC 2606 / RFC 6761 / RFC 6762)
- **Por qué NO usar `.local`:** Según RFC 6762, `.local` está reservado exclusivamente para mDNS (Multicast DNS). Intentar usarlo sin un responder mDNS explícito genera retardos por timeouts o fallos en Windows.
- **Por qué NO usar `.localhost` directo sin hosts:** En Windows 10/11, los subdominios de `.localhost` (como `jardin-zen.localhost`) fallan si el resolver nativo de Windows (WinDNS) no tiene habilitada la resolución de subdominios loopback.
- **Estándar seguro:** Se utiliza `http://localhost:8765` de forma universal y nativa sin privilegios de administrador.
- **Alias amigable reservado (RFC 2606):** Se define `jardin-zen.test` (TLD `.test` reservado formalmente por IETF para pruebas locales). Para asociar `jardin-zen.test` a `127.0.0.1`, se utiliza el archivo `C:\Windows\System32\drivers\etc\hosts`.

### Enlace exclusivo de red
El servidor en `visor.py` escucha **únicamente** en `127.0.0.1`. No se enlaza a `0.0.0.0`, no abre puertos en el Firewall de Windows para LAN, ni realiza conexiones hacia Internet.

---

## 3. Configuración y Scripts de Administración

### 3.1. Gestión de la Tarea Programada del Visor

El script `visor_daemon.py` proporciona la interfaz unificada para gestionar el daemon:

```powershell
# Instalar / Registrar la tarea programada de inicio de sesión (logon)
python visor_daemon.py install

# Consultar el estado del daemon, tarea programada y endpoint de salud
python visor_daemon.py status

# Iniciar el visor en segundo plano (si no está corriendo)
python visor_daemon.py start

# Detener el visor en segundo plano
python visor_daemon.py stop

# Desinstalar la tarea programada
python visor_daemon.py uninstall
```

También se incluyen ejecutables directos `.cmd` para el usuario:
- `INSTALAR_VISOR_AUTORUN.cmd`: Registra la tarea programada `JardinZen_Visor` al iniciar sesión.
- `DESINSTALAR_VISOR_AUTORUN.cmd`: Elimina la tarea programada `JardinZen_Visor`.
- `ABRIR_JARDIN.cmd`: Verifica si el daemon ya está corriendo; si no lo está, lo arranca en segundo plano y abre la URL local en el navegador predeterminado.
- `DETENER_JARDIN.cmd`: Detiene limpiamente cualquier proceso visor activo en el puerto 8765.

---

## 4. Configuración del Dominio Local y Reversión (Rollback)

### Procedimiento para Activar `jardin-zen.test` (Requiere Elevación de Administrador)

Debido a que `C:\Windows\System32\drivers\etc\hosts` es un recurso protegido del sistema operativo Windows, el script `configurar_dominio.ps1` automatiza la adición o remoción solicitando elevación solo si es necesario:

```powershell
# Ejecutar en PowerShell como Administrador:
powershell.exe -ExecutionPolicy Bypass -File .\configurar_dominio.ps1 -Install
```

Esto añade al final de `C:\Windows\System32\drivers\etc\hosts` la línea:
```text
127.0.0.1    jardin-zen.test
```

Una vez agregado, el visor es accesible directamente en:
```text
http://jardin-zen.test:8765
```

### Procedimiento de Reversión (Rollback) Exacto

Para eliminar el alias local y dejar el archivo `hosts` en su estado original:

```powershell
# Ejecutar en PowerShell como Administrador:
powershell.exe -ExecutionPolicy Bypass -File .\configurar_dominio.ps1 -Uninstall
```

O manualmente:
1. Abrir el Bloc de Notas como Administrador (`notepad.exe`).
2. Abrir el archivo `C:\Windows\System32\drivers\etc\hosts`.
3. Eliminar la línea `127.0.0.1    jardin-zen.test` y guardar los cambios.
4. Ejecutar en consola: `ipconfig /flushdns`.

---

## 5. Endpoints de Verificación de Salud (Health Checks)

- **Salud del Daemon:** `GET http://127.0.0.1:8765/api/health`
  - Respuesta esperada (actualizada en JZ-029):
    ```json
    {
      "app": "JardineroVisor",
      "build": "JZ-029-visor-alias-v1",
      "proposal_build": "jz018-paginated-v3",
      "proposal_api": true,
      "brain_build": "jz026-corpus-coverage-v1",
      "daemon": {
        "status": "healthy",
        "single_instance": true,
        "pid": 40824,
        "domain_alias": "jardin-zen.test"
      },
      "alias": {
        "domain": "jardin-zen.test",
        "configured": false,
        "configured_ip": null,
        "resolved": false,
        "resolved_ip": null,
        "error": "[Errno 11001] getaddrinfo failed",
        "elevation_required": true,
        "standard_url": "http://localhost:8765",
        "alias_url": "http://jardin-zen.test:8765"
      },
      "host": "127.0.0.1",
      "port": 8765
    }
    ```
- **Monitoreo desde el Visor:** El panel web muestra en tiempo real el estado de la tarea `JardinZen_Visor`, de la tarea `JardinZen_Jardinero` y la distinción estricta entre alias configurado en `hosts` y resolución DNS real.
