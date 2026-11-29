#!/usr/bin/env python3
import argparse
import json
import os
import random
import socket
import time
import uuid
from datetime import datetime, timezone
from awscrt import mqtt
from awsiot import mqtt_connection_builder


def obtener_ip_local() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def validar_archivo(ruta: str, descripcion: str) -> str:
    ruta = os.path.abspath(ruta)
    if not os.path.isfile(ruta):
        raise argparse.ArgumentTypeError(f"No existe el {descripcion}: {ruta}")
    return ruta


def main():
    parser = argparse.ArgumentParser(description="Nodo sensor IoT individual en Mininet")
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--cert", required=True, type=lambda ruta: validar_archivo(ruta, "certificado"))
    parser.add_argument("--key", required=True, type=lambda ruta: validar_archivo(ruta, "clave privada"))
    parser.add_argument("--ca", required=True, type=lambda ruta: validar_archivo(ruta, "CA"))
    parser.add_argument("--interval", type=float, default=5.0, help="Segundos entre lecturas")
    parser.add_argument("--flip-prob", type=float, default=0.3, help="Probabilidad de cambio de estado")
    parser.add_argument("--once", action="store_true", help="Enviar una sola lectura y salir")
    args = parser.parse_args()

    if args.interval <= 0:
        parser.error("--interval debe ser mayor que cero")
    if not 0.0 <= args.flip_prob <= 1.0:
        parser.error("--flip-prob debe estar entre 0 y 1")

    # Identidad propia inyectada en el nodo virtual de Mininet
    cliente_id = os.environ.get("CLIENTE_ID", "1")
    sede_id = os.environ.get("SEDE_ID", "1")
    sensor_id = os.environ.get("SENSOR_ID", "1")
    hostname = socket.gethostname()
    ip_virtual = obtener_ip_local()

    # Client ID único que cumple con tu política AWS IoT (client/parkflow-*)
    client_id = f"parkflow-c{cliente_id}-s{sede_id}-sensor{sensor_id}"
    topic = f"parkflow/telemetry/{cliente_id}/{sede_id}/{sensor_id}"

    mqtt_connection = mqtt_connection_builder.mtls_from_path(
        endpoint=args.endpoint,
        cert_filepath=args.cert,
        pri_key_filepath=args.key,
        ca_filepath=args.ca,
        client_id=client_id,
        clean_session=False,
        keep_alive_secs=30,
    )

    print(f"[{hostname} | {ip_virtual}] Conectando {client_id} -> {args.endpoint} ...")
    mqtt_connection.connect().result()
    print(f"[{hostname} | {ip_virtual}] Conectado. Publicando en '{topic}'")

    estado_actual = random.choice(["libre", "ocupado"])

    try:
        while True:
            if random.random() < args.flip_prob:
                estado_actual = "ocupado" if estado_actual == "libre" else "libre"

            # Incluye los datos del tópico que el worker valida antes de persistir.
            payload = {
                "event_id": str(uuid.uuid4()),
                "sensor_id": str(sensor_id),
                "estado": estado_actual,
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "topic_cliente_id": str(cliente_id),
                "topic_sede_id": str(sede_id),
                "topic_sensor_id": str(sensor_id),
            }

            mqtt_connection.publish(
                topic=topic,
                payload=json.dumps(payload),
                qos=mqtt.QoS.AT_LEAST_ONCE,
            )[0].result()

            print(f"[{hostname} | {ip_virtual}] Enviado -> sensor={sensor_id} estado={estado_actual}")

            if args.once:
                break
            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass
    finally:
        mqtt_connection.disconnect().result()


if __name__ == "__main__":
    main()