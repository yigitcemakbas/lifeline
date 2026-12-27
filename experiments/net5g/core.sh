#!/bin/bash
# All functions of the 5G core in one container: configuration, tunnel device, and start.
set -e; C=/tmp/o5; mkdir -p $C /opt/open5gs/var/log/open5gs; IP=172.30.0.10; DB=mongodb://172.30.0.11/open5gs
ip tuntap add name ogstun mode tun; ip addr add 10.45.0.1/16 dev ogstun; ip link set ogstun up; echo 1 > /proc/sys/net/ipv4/ip_forward
S="{plmn_id: {mcc: 999, mnc: 70}"
w() { f=$1; shift; { echo "logger: {file: {path: /tmp/o5/$f.log}, level: ${LEVEL:-info}}"; echo "global: {max: {ue: 128}}"; cat; } > $C/$f.yaml; }
sbi() { echo "  sbi: {server: [{address: 127.0.0.$1, port: 7777}], client: {scp: [{uri: 'http://127.0.0.200:7777'}]}}"; }
w nrf <<< $'nrf:\n  serving: [{plmn_id: {mcc: 999, mnc: 70}}]\n  sbi: {server: [{address: 127.0.0.10, port: 7777}]}'
w scp <<< $'scp:\n  sbi: {server: [{address: 127.0.0.200, port: 7777}], client: {nrf: [{uri: "http://127.0.0.10:7777"}]}}'
{ echo "amf:"; sbi 5; cat <<X
  ngap: {server: [{address: $IP}]}
  guami: [{plmn_id: {mcc: 999, mnc: 70}, amf_id: {region: 2, set: 1}}]
  tai: [{plmn_id: {mcc: 999, mnc: 70}, tac: 1}]
  plmn_support: [{plmn_id: {mcc: 999, mnc: 70}, s_nssai: [{sst: 1}]}]
  security: {integrity_order: [NIA2, NIA1, NIA0], ciphering_order: [NEA0, NEA1, NEA2]}
  network_name: {full: Test}
  amf_name: amf0
  time: {t3512: {value: 540}}
X
} | w amf
{ echo "smf:"; sbi 4; cat <<X
  pfcp: {server: [{address: 127.0.0.4}], client: {upf: [{address: 127.0.0.7}]}}
  gtpc: {server: [{address: 127.0.0.4}]}
  gtpu: {server: [{address: 127.0.0.4}]}
  session: [{subnet: 10.45.0.0/16, gateway: 10.45.0.1, dnn: internet}]
  dns: [172.30.0.30]
  mtu: 1400
X
} | w smf
w upf <<< "upf:
  pfcp: {server: [{address: 127.0.0.7}]}
  gtpu: {server: [{address: $IP}]}
  session: [{subnet: 10.45.0.0/16, gateway: 10.45.0.1, dnn: internet}]"
{ echo "ausf:"; sbi 11; } | w ausf
{ echo "udm:"; sbi 12; } | w udm
{ echo "db_uri: $DB"; echo "udr:"; sbi 20; } | w udr
{ echo "db_uri: $DB"; echo "pcf:"; sbi 13; } | w pcf
{ echo "bsf:"; sbi 15; } | w bsf
{ echo "nssf:"; echo "  sbi: {server: [{address: 127.0.0.14, port: 7777}], client: {scp: [{uri: 'http://127.0.0.200:7777'}], nsi: [{uri: 'http://127.0.0.10:7777', s_nssai: {sst: 1}}]}}"; } | w nssf
cd /opt/open5gs/bin
for n in nrf scp upf smf amf ausf udm udr pcf bsf nssf; do ./open5gs-${n}d -c $C/$n.yaml > $C/$n.out 2>&1 & sleep .5; done
wait
