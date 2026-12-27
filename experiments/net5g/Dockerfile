FROM debian:trixie-slim
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends kamailio kamailio-ims-modules baresip-core sip-tester iproute2 iptables iputils-ping procps tcpdump python3 python3-pydantic python3-dotenv python3-numpy python3-networkx >/dev/null && rm -rf /var/lib/apt/lists/*
