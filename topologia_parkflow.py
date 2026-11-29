#!/usr/bin/env python3
import os
import shlex
import sys
from mininet.net import Mininet
from mininet.node import RemoteController, OVSKernelSwitch
from mininet.cli import CLI
from mininet.log import setLogLevel, info

# Configuración de AWS IoT Core, configurable mediante variables de entorno
IOT_ENDPOINT = os.environ.get("IOT_ENDPOINT", "").strip()
CERT_PATH = os.environ.get("IOT_CERT_PATH", os.path.abspath("cert.pem"))
KEY_PATH = os.environ.get("IOT_KEY_PATH", os.path.abspath("private.key"))
CA_PATH = os.environ.get("IOT_CA_PATH", os.path.abspath("AmazonRootCA1.pem"))
SENSOR_INTERVAL = os.environ.get("SENSOR_INTERVAL", "5")
SENSOR_ONCE = os.environ.get("SENSOR_ONCE", "").strip().lower() in {"1", "true", "yes"}
SENSOR_FLIP_PROB = os.environ.get("SENSOR_FLIP_PROB", "0.3")
SENSOR_GATEWAY = "192.168.10.129"
SENSOR_SUBNET = "192.168.10.128/28"

# Inventario de sensores simulados (cada entrada crea un nodo real aislado en Mininet)
SENSORES = [
    {"nombre": "s_1_1_1", "cliente": "1", "sede": "1", "sensor_id": "1", "ap": "ap1", "ip": "192.168.10.138/28", "mac": "00:00:00:00:01:01"},
    {"nombre": "s_1_1_2", "cliente": "1", "sede": "1", "sensor_id": "2", "ap": "ap1", "ip": "192.168.10.139/28", "mac": "00:00:00:00:01:02"},
    {"nombre": "s_1_1_3", "cliente": "1", "sede": "1", "sensor_id": "3", "ap": "ap1", "ip": "192.168.10.140/28", "mac": "00:00:00:00:01:03"},
    {"nombre": "s_1_1_4", "cliente": "1", "sede": "1", "sensor_id": "4", "ap": "ap2", "ip": "192.168.10.141/28", "mac": "00:00:00:00:01:04"},
    {"nombre": "s_1_1_5", "cliente": "1", "sede": "1", "sensor_id": "5", "ap": "ap2", "ip": "192.168.10.142/28", "mac": "00:00:00:00:01:05"},
]


def iniciar_topologia():
    if not IOT_ENDPOINT:
        raise RuntimeError(
            "IOT_ENDPOINT no está configurado. Ejemplo: "
            "export IOT_ENDPOINT=xxxxx-ats.iot.us-east-2.amazonaws.com antes de iniciar la topología."
        )

    certificados = {
        "certificado": CERT_PATH,
        "clave privada": KEY_PATH,
        "CA": CA_PATH,
    }
    faltantes = [nombre for nombre, ruta in certificados.items() if not os.path.isfile(ruta)]
    if faltantes:
        raise RuntimeError(
            "Faltan archivos requeridos: "
            + ", ".join(f"{nombre} ({ruta})" for nombre, ruta in certificados.items() if not os.path.isfile(ruta))
        )

    cliente_id = os.environ.get("PARKFLOW_CLIENTE_ID", "").strip()
    sede_id = os.environ.get("PARKFLOW_SEDE_ID", "").strip()
    sensor_ids = [
        sensor_id.strip()
        for sensor_id in os.environ.get("PARKFLOW_SENSOR_IDS", "").split(",")
        if sensor_id.strip()
    ]
    if not cliente_id or not sede_id:
        raise RuntimeError("Configura PARKFLOW_CLIENTE_ID y PARKFLOW_SEDE_ID con IDs existentes en el backend.")
    if len(sensor_ids) != len(SENSORES) or len(set(sensor_ids)) != len(sensor_ids):
        raise RuntimeError(
            f"PARKFLOW_SENSOR_IDS debe contener {len(SENSORES)} IDs únicos existentes, separados por comas."
        )
    try:
        interval = float(SENSOR_INTERVAL)
        flip_prob = float(SENSOR_FLIP_PROB)
    except ValueError as exc:
        raise RuntimeError("SENSOR_INTERVAL y SENSOR_FLIP_PROB deben ser valores numéricos.") from exc
    if interval <= 0 or not 0 <= flip_prob <= 1:
        raise RuntimeError("SENSOR_INTERVAL debe ser mayor que cero y SENSOR_FLIP_PROB estar entre 0 y 1.")

    for cfg, sensor_id in zip(SENSORES, sensor_ids):
        cfg["cliente"] = cliente_id
        cfg["sede"] = sede_id
        cfg["sensor_id"] = sensor_id

    net = Mininet(controller=RemoteController, switch=OVSKernelSwitch)

    info("*** Conectando controlador SDN Ryu\n")
    net.addController("c0", controller=RemoteController, ip="127.0.0.1", port=6653)

    info("*** Creando Switch Core (s1) y Access Points (ap1, ap2)\n")
    s1 = net.addSwitch("s1", dpid="0000000000000001", protocols="OpenFlow13")
    aps = {
        "ap1": net.addSwitch("ap1", dpid="0000000000000002", protocols="OpenFlow13"),
        "ap2": net.addSwitch("ap2", dpid="0000000000000003", protocols="OpenFlow13"),
    }

    net.addLink(s1, aps["ap1"])
    net.addLink(s1, aps["ap2"])

    nodos_sensores = []
    for cfg in SENSORES:
        host = net.addHost(
            cfg["nombre"],
            ip=cfg["ip"],
            mac=cfg["mac"],
            privateDirs=["/etc/resolv.conf"],
        )
        net.addLink(aps[cfg["ap"]], host)
        nodos_sensores.append((host, cfg))

    info("*** Configurando salida NAT hacia AWS IoT Core\n")
    nat = net.addNAT(ip=f"{SENSOR_GATEWAY}/28", connect=True)
    nat.configDefault()

    net.start()

    procesos = []
    try:
        default_route = nat.cmd("ip -4 route show default").strip()
        route_parts = default_route.split()
        if "dev" not in route_parts:
            raise RuntimeError(f"El nodo NAT no tiene ruta IPv4 por defecto: {default_route or 'vacía'}")
        external_interface = route_parts[route_parts.index("dev") + 1]
        nat_interface = nat.defaultIntf().name

        nat_rules = (
            f"iptables -t nat -C POSTROUTING -s {SENSOR_SUBNET} -o {shlex.quote(external_interface)} "
            f"-j MASQUERADE 2>/dev/null || iptables -t nat -I POSTROUTING 1 -s {SENSOR_SUBNET} "
            f"-o {shlex.quote(external_interface)} -j MASQUERADE",
            f"iptables -C FORWARD -i {shlex.quote(nat_interface)} -o {shlex.quote(external_interface)} "
            f"-s {SENSOR_SUBNET} -j ACCEPT 2>/dev/null || iptables -I FORWARD 1 -i "
            f"{shlex.quote(nat_interface)} -o {shlex.quote(external_interface)} -s {SENSOR_SUBNET} -j ACCEPT",
            f"iptables -C FORWARD -i {shlex.quote(external_interface)} -o {shlex.quote(nat_interface)} "
            f"-d {SENSOR_SUBNET} -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT 2>/dev/null "
            f"|| iptables -I FORWARD 1 -i {shlex.quote(external_interface)} "
            f"-o {shlex.quote(nat_interface)} -d {SENSOR_SUBNET} "
            "-m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT",
        )
        for rule in nat_rules:
            result = nat.cmd(f"({rule}) && echo __NAT_RULE_DONE__")
            if "__NAT_RULE_DONE__" not in result:
                raise RuntimeError(f"No se pudo instalar una regla de salida NAT: {result.strip()}")

        for host, cfg in nodos_sensores:
            host.cmd(f"ip route replace default via {SENSOR_GATEWAY}")
            ruta_default = host.cmd("ip -4 route show default").strip()
            if f"via {SENSOR_GATEWAY}" not in ruta_default:
                raise RuntimeError(
                    f"No se pudo configurar la ruta por defecto de {cfg['nombre']}: "
                    f"{ruta_default or 'sin ruta por defecto'}"
                )

        info("*** Iniciando firmware simulado en cada sensor individual\n")
        for host, cfg in nodos_sensores:
            host.cmd("echo 'nameserver 8.8.8.8' > /etc/resolv.conf")
            log_file = f"/tmp/{cfg['nombre']}.log"
            cmd = (
                f"CLIENTE_ID={cfg['cliente']} SEDE_ID={cfg['sede']} SENSOR_ID={cfg['sensor_id']} "
                f"{shlex.quote(sys.executable)} -u sensor_sdn.py "
                f"--endpoint {shlex.quote(IOT_ENDPOINT)} "
                f"--cert {shlex.quote(CERT_PATH)} "
                f"--key {shlex.quote(KEY_PATH)} "
                f"--ca {shlex.quote(CA_PATH)} "
                f"--interval {interval} --flip-prob {flip_prob}"
                f"{' --once' if SENSOR_ONCE else ''} > {log_file} 2>&1"
            )
            procesos.append(host.popen(cmd, shell=True))
            info(f"   -> {cfg['nombre']} ({cfg['ip']} | MAC {cfg['mac']}) conectado a {cfg['ap']}\n")

        info("*** Sensores iniciados; consulta sus logs en /tmp/s_1_1_*.log.\n")
        CLI(net)
    finally:
        for proceso in procesos:
            if proceso.poll() is None:
                proceso.terminate()
        net.stop()


if __name__ == "__main__":
    setLogLevel("info")
    iniciar_topologia()