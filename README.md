# Parkflow SDN

Este repositorio contiene una topología de red simulada con Mininet, un
controlador OpenFlow basado en Ryu y varios sensores que publican telemetría
MQTT con TLS en AWS IoT Core.

## Cómo encaja con los otros proyectos

- **ParkflowFrontend** es la interfaz web y consume la API HTTP del backend.
- **ParkflowBackend** sirve la API y procesa telemetría que recibe desde una
  cola AWS SQS.
- **Parkflow-SDN** simula los sensores y su red. Los sensores publican en AWS
  IoT Core; no envían MQTT directamente al frontend ni a la API HTTP local.

Por tanto, el frontend y el backend pueden iniciarse y probarse sin este
repositorio. Para que los eventos de esta simulación aparezcan en Parkflow, es
necesario configurar el flujo AWS IoT Core → SQS → worker del backend. La regla
de AWS IoT debe pasar
el JSON completo a la cola y el worker debe estar configurado con la URL de esa
cola y permisos para leerla. El certificado del sensor debe poder conectarse
con los `client_id` generados y publicar en el tópico
`parkflow/telemetry/<cliente>/<sede>/<sensor>`.

El worker valida `event_id`, `sensor_id`, `estado`, `observed_at`,
`topic_cliente_id`, `topic_sede_id` y `topic_sensor_id`. Los tres últimos campos
los incluye `sensor_sdn.py`. Los IDs enviados deben coincidir con un cliente,
una sede y sensores registrados en la base de datos del backend. Si no,
el worker no podrá asociar el evento a una plaza.

## Qué hace cada archivo

- `parkflow_controller.py`: aplicación Ryu para OpenFlow 1.3. Aprende
  direcciones MAC por switch y reenvía tráfico entre hosts.
- `topologia_parkflow.py`: crea un switch core, dos switches de acceso, cinco
  hosts sensor y una salida NAT. Lanza un proceso `sensor_sdn.py` en cada host.
- `sensor_sdn.py`: conecta con mTLS a AWS IoT Core y publica estados `libre` o
  `ocupado` con el esquema que espera el worker.

La topología está pensada para ejecutarse en Linux con permisos de
administrador. Mininet configura interfaces y reglas de red en el host, así que
no es una simulación puramente de aplicación ni un modo de despliegue local del
frontend/backend.

## Requisitos

- Linux (por ejemplo, Ubuntu); Mininet no se ejecuta de forma nativa en
  Windows/macOS.
- Python compatible con las versiones instaladas de Mininet y Ryu.
- Mininet, Open vSwitch y Ryu.
- AWS IoT Device SDK para Python (`awsiotsdk`), que proporciona `awsiot` y
  `awscrt`.
- Un endpoint de AWS IoT Core y los archivos del certificado de dispositivo,
  clave privada y CA raíz.
- Una regla IoT/SQS y configuración del worker si se quiere que los eventos
  aparezcan en Parkflow.

## Preparación del entorno Python

La preparación se realiza desde una terminal, primero ubicándose en la carpeta
de este repositorio:

```bash
cd /ruta/al/repositorio/Parkflow-SDN
```

Mininet y Open vSwitch se instalan con el gestor de paquetes de la distribución.
En Ubuntu, por ejemplo:

```bash
sudo apt update
sudo apt install mininet openvswitch-switch python3-venv
```

Ryu 4.34 se instaló en un entorno virtual que usa Python 3.9. En Ubuntu 24.04
(incluido Pop!_OS 24.04), Python 3.9 no viene instalado por defecto. Añade el
PPA de Deadsnakes e instala el intérprete y el módulo `venv` específico de esa
versión:

```bash
sudo apt update
sudo apt install software-properties-common
sudo add-apt-repository ppa:deadsnakes/ppa
sudo apt update
sudo apt install python3.9 python3.9-venv
python3.9 --version
```

El último comando debe mostrar una versión `Python 3.9.x`. No reemplaces ni
modifiques el Python predeterminado del sistema: se invoca explícitamente
`python3.9` para crear el entorno aislado que usa Ryu.

Desde la carpeta del repositorio, crea y activa el entorno virtual con acceso a
los paquetes del sistema. Esa opción permite que el entorno use Mininet,
instalado mediante `apt`. Después instala Ryu y el SDK de AWS:

```bash
python3.9 -m venv --system-site-packages .venv
source .venv/bin/activate
python --version
python -m pip install --upgrade pip
python -m pip install "ryu==4.34" awsiotsdk
```

`ryu-manager` queda instalado dentro de `.venv`; activa el entorno en cada
terminal nueva antes de ejecutarlo. Verifica que Ryu y Mininet estén disponibles:

```bash
ryu-manager --version
python -c "from mininet.net import Mininet; print('Mininet disponible')"
```

La versión usada en este repositorio es Python 3.9 y Ryu 4.34. Si `.venv` ya
existe, no es necesario recrearla ni reinstalar los paquetes: basta con ubicarse
en el directorio del repositorio y ejecutar `source .venv/bin/activate` al
abrir cada terminal nueva. La topología también necesita Mininet accesible en
ese entorno; por eso se crea con `--system-site-packages`.

## Configuración de AWS y de los IDs

Las claves y certificados privados no deben guardarse en Git. La topología lee
los siguientes valores de variables de entorno:

| Variable | Descripción |
| --- | --- |
| `IOT_ENDPOINT` | Endpoint de datos de AWS IoT Core, sin `https://`. |
| `IOT_CERT_PATH` | Ruta al certificado del dispositivo; por defecto `cert.pem` en esta carpeta. |
| `IOT_KEY_PATH` | Ruta a la clave privada; por defecto `private.key` en esta carpeta. |
| `IOT_CA_PATH` | Ruta a la CA raíz; por defecto `AmazonRootCA1.pem` en esta carpeta. |
| `PARKFLOW_CLIENTE_ID` | ID de cliente existente en el backend. |
| `PARKFLOW_SEDE_ID` | ID de sede de ese cliente. |
| `PARKFLOW_SENSOR_IDS` | Cinco IDs únicos de sensores ya registrados, separados por comas. |
| `SENSOR_INTERVAL` | Tiempo entre publicaciones, en segundos; por defecto `5`. |
| `SENSOR_FLIP_PROB` | Probabilidad de cambiar el estado en cada envío; por defecto `0.3`. |
| `SENSOR_ONCE` | Si vale `1`, cada sensor publica una vez y termina. |

La política del certificado en AWS IoT debe permitir la conexión de los cinco
identificadores `parkflow-c<cliente>-s<sede>-sensor<sensor>` y publicar en el
tópico correspondiente. La regla de IoT debe configurarse para el patrón
`parkflow/telemetry/+/+/+` y pasar el contenido íntegro del mensaje a la cola
SQS. La acción de la regla requiere permiso para enviar mensajes a esa cola.
El worker del backend debe utilizar la misma cola y una identidad AWS con
permisos para recibir y eliminar mensajes.

Las variables se configuran desde esta carpeta. Los valores de ejemplo deben
sustituirse por los valores reales del entorno:

```bash
export IOT_ENDPOINT="xxxxxxxx-ats.iot.us-east-2.amazonaws.com"
export IOT_CERT_PATH="$PWD/cert.pem"
export IOT_KEY_PATH="$PWD/private.key"
export IOT_CA_PATH="$PWD/AmazonRootCA1.pem"

export PARKFLOW_CLIENTE_ID="ID_REAL_CLIENTE"
export PARKFLOW_SEDE_ID="ID_REAL_SEDE"
export PARKFLOW_SENSOR_IDS="ID_SENSOR_1,ID_SENSOR_2,ID_SENSOR_3,ID_SENSOR_4,ID_SENSOR_5"
```

Antes de iniciar Mininet, se debe comprobar que los tres archivos de
credenciales existen y que los IDs coinciden con los registros de la base de
datos del backend.

## Ejecución

La ejecución requiere dos terminales, ambas ubicadas en la carpeta
`Parkflow-SDN` y con el entorno activado. En la primera terminal se inicia Ryu:

```bash
cd /ruta/al/repositorio/Parkflow-SDN
source .venv/bin/activate
ryu-manager --ofp-tcp-listen-port 6653 parkflow_controller.py
```

En la segunda terminal se configuran las mismas variables de AWS e IDs. Las
variables exportadas en una terminal no se comparten automáticamente con la
otra. También se activa `.venv` y se ejecuta la topología:

```bash
cd /ruta/al/repositorio/Parkflow-SDN
source .venv/bin/activate

export IOT_ENDPOINT="xxxxxxxx-ats.iot.us-east-2.amazonaws.com"
export IOT_CERT_PATH="$PWD/cert.pem"
export IOT_KEY_PATH="$PWD/private.key"
export IOT_CA_PATH="$PWD/AmazonRootCA1.pem"
export PARKFLOW_CLIENTE_ID="ID_REAL_CLIENTE"
export PARKFLOW_SEDE_ID="ID_REAL_SEDE"
export PARKFLOW_SENSOR_IDS="ID_SENSOR_1,ID_SENSOR_2,ID_SENSOR_3,ID_SENSOR_4,ID_SENSOR_5"

sudo --preserve-env=IOT_ENDPOINT,IOT_CERT_PATH,IOT_KEY_PATH,IOT_CA_PATH,PARKFLOW_CLIENTE_ID,PARKFLOW_SEDE_ID,PARKFLOW_SENSOR_IDS \
  "$PWD/.venv/bin/python" topologia_parkflow.py
```

La topología entra en la CLI de Mininet. `pingall` permite probar conectividad
entre hosts; `exit` detiene la simulación. La salida de cada publicador se
guarda en `/tmp/s_1_1_1.log` a `/tmp/s_1_1_5.log`. Estos archivos permiten
diagnosticar fallos de conexión MQTT.
Al iniciar, la topología asigna al nodo NAT `192.168.10.129/28` y configura
`192.168.10.129` como ruta por defecto de cada sensor. Los sensores usan las
direcciones `192.168.10.138/28` a `192.168.10.142/28`. También detecta la
interfaz externa del NAT y añade reglas `MASQUERADE`/`FORWARD` para esta
subred, de modo que no dependa de las reglas predeterminadas de Mininet para
`10.0.0.0/8`.

Para enviar un único evento por sensor, se define `SENSOR_ONCE=1` antes de la
ejecución y se añade `SENSOR_ONCE` a la lista de variables preservadas por
`sudo`:

```bash
export SENSOR_ONCE=1
sudo --preserve-env=IOT_ENDPOINT,IOT_CERT_PATH,IOT_KEY_PATH,IOT_CA_PATH,PARKFLOW_CLIENTE_ID,PARKFLOW_SEDE_ID,PARKFLOW_SENSOR_IDS,SENSOR_ONCE \
  "$PWD/.venv/bin/python" topologia_parkflow.py
```

Para mantener la publicación continua, `SENSOR_ONCE` debe permanecer sin
definir. En ambos casos, los eventos llegarán a la aplicación únicamente si la
regla IoT, SQS y el worker del backend están configurados y en funcionamiento.

## Prueba local de frontend/backend sin SDN

Para desarrollar únicamente la interfaz y la API, `ParkflowBackend` y
`ParkflowFrontend` se inician siguiendo sus respectivos README. El frontend
puede utilizar el proxy de Vite hacia la API local:

```bash
VITE_API_PROXY_TARGET=http://127.0.0.1:8000 npm run dev
```

En ese modo no es necesario iniciar Ryu ni Mininet. Para probar telemetría con
el simulador SDN se requieren AWS IoT Core, SQS y sensores registrados; el
simulador no publica directamente en el backend local.

## Solución de problemas

- **`No module named mininet`**: Mininet debe instalarse en el sistema y `.venv`
  debe crearse con `--system-site-packages`; a continuación, se debe activar el
  entorno.
- **`ryu-manager: command not found`**: se debe activar el entorno donde está
  instalado Ryu y comprobar su compatibilidad con la versión de Python.
- **Falta `IOT_ENDPOINT` o algún certificado**: se deben definir las variables
  indicadas y comprobar las rutas antes de iniciar la topología.
- **Los sensores conectan pero el backend no muestra datos**: se recomienda
  revisar la regla AWS IoT hacia SQS, los permisos de envío y recepción, los
  logs del worker, los IDs en la base y la presencia de todos los campos
  requeridos en el payload.
- **El sensor no aparece en la base**: el cliente, la sede, la plaza y el sensor
  deben registrarse primero en el backend; las variables deben contener sus
  IDs reales.

La topología debe ejecutarse únicamente en equipos y redes autorizados.
Mininet crea interfaces y reglas de red en el equipo anfitrión.
