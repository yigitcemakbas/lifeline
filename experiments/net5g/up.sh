#!/bin/zsh
# Start the network: 5G core (Open5GS), radio and handset stacks (UERANSIM), SIP proxies (Kamailio), and Lifeline.
# Usage: ./up.sh <phones> <channels> [KEEP]      Stop with ./down.sh
set -e; cd "${0:a:h}"; ROOT=$PWD/../..; N=$1; CH=$2; NET=lifeline5g; I=lifeline-5g-phones
./down.sh; docker network create --subnet 172.30.0.0/24 $NET >/dev/null
run() { docker run -d --name l5g-$1 --network $NET --ip 172.30.0.$2 "${@:3}" >/dev/null; }
run db 11 mongo:7.0 --quiet --wiredTigerCacheSizeGB 0.25
until docker exec l5g-db mongosh --quiet --eval 'db.runCommand({ping:1}).ok' >/dev/null 2>&1; do sleep 1; done
docker exec l5g-db mongosh --quiet open5gs --eval "
for (let i = 1; i <= $N; i++) { const a = {downlink: {value: 1, unit: 3}, uplink: {value: 1, unit: 3}};
  db.subscribers.insertOne({imsi: '99970' + String(i).padStart(10, '0'), msisdn: [], imeisv: [], mme_host: [], mm_realm: [], purge_flag: [], schema_version: 1,
    slice: [{sst: 1, default_indicator: true, session: [{name: 'internet', type: 1, ambr: a, pcc_rule: [], qos: {index: 9, arp: {priority_level: 8, pre_emption_capability: 1, pre_emption_vulnerability: 1}}}]}],
    security: {k: '465B5CE8B199B49FAA5F0A2EE238A6BC', op: null, opc: 'E8ED289DEBA952E4283B54E88E6183CA', amf: '8000'}, ambr: a,
    access_restriction_data: 32, network_access_mode: 0, subscriber_status: 0, operator_determined_barring: 0, subscribed_rau_tau_timer: 12}); }" >/dev/null
run core 10 --user root --privileged -e DB_URI=mongodb://172.30.0.11/open5gs -v $PWD:/x:ro --entrypoint /bin/bash gradiant/open5gs:2.7.2 /x/core.sh
run ims 30 --cap-add NET_ADMIN -v $PWD:/x:ro $I sh -c "ip route add 10.45.0.0/16 via 172.30.0.10; kamailio -DD -E -f /x/registrar.cfg ${3:+-A KEEP} & exec kamailio -DD -E -f /x/edge.cfg ${3:+-A KEEP}"
SP=(${ROOT:a}/.venv/lib/python3*/site-packages); DEPS=()  # the client of the language model consists of Python files only, so the container can use them
for d in groq httpx httpcore h11 anyio sniffio certifi idna distro; do DEPS+=(-v $SP[1]/${d}:/deps/${d}:ro); done
run lifeline 40 -v $ROOT:/r:ro $DEPS --env-file $ROOT/.env -e PYTHONDONTWRITEBYTECODE=1 $I python3 -u /r/experiments/net5g/lifeline_child.py $CH
sleep 7
cat > /tmp/l5g-gnb.yaml <<X
{mcc: '999', mnc: '70', nci: '0x000000010', idLength: 32, tac: 1, linkIp: 172.30.0.20, ngapIp: 172.30.0.20, gtpIp: 172.30.0.20, ignoreStreamIds: true,
 amfConfigs: [{address: 172.30.0.10, port: 38412}], slices: [{sst: 1}]}
X
cat > /tmp/l5g-ue.yaml <<X
{supi: imsi-999700000000001, mcc: '999', mnc: '70', key: 465B5CE8B199B49FAA5F0A2EE238A6BC, op: E8ED289DEBA952E4283B54E88E6183CA, opType: OPC, amf: '8000',
 imei: '356938035643803', imeiSv: '4370816125816151', gnbSearchList: [172.30.0.20], uacAic: {mps: false, mcs: false},
 uacAcc: {normalClass: 0, class11: false, class12: false, class13: false, class14: false, class15: false}, sessions: [{type: IPv4, apn: internet, slice: {sst: 1}}],
 configured-nssai: [{sst: 1}], default-nssai: [{sst: 1}], integrity: {IA1: true, IA2: true, IA3: true}, ciphering: {EA1: true, EA2: true, EA3: true}, integrityMaxRate: {uplink: full, downlink: full}}
X
docker create --name l5g-gnb --network $NET --ip 172.30.0.20 --entrypoint nr-gnb gradiant/ueransim:3.2.6 -c /gnb.yaml >/dev/null; docker cp -q /tmp/l5g-gnb.yaml l5g-gnb:/gnb.yaml; docker start l5g-gnb >/dev/null; sleep 2
docker create --name l5g-ue --network $NET --ip 172.30.0.21 --cap-add NET_ADMIN --device /dev/net/tun --entrypoint nr-ue gradiant/ueransim:3.2.6 -c /ue.yaml -n $N >/dev/null; docker cp -q /tmp/l5g-ue.yaml l5g-ue:/ue.yaml; docker start l5g-ue >/dev/null
for i in {1..40}; do [[ $(docker logs l5g-ue 2>&1 | grep -c "TUN interface") -ge $N ]] && break; sleep 1; done
echo "handsets with a data session: $(docker logs l5g-ue 2>&1 | grep -c 'TUN interface') of $N"
docker run -d --name l5g-phones --network container:l5g-ue -v $ROOT:/r:ro $I sleep 100000 >/dev/null
