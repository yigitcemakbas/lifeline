#!/bin/zsh
# Remove the containers and the network of this experiment, and nothing else.
for c in phones ue gnb lifeline ims core db; do docker rm -f -v l5g-$c >/dev/null 2>&1; done; docker network rm lifeline5g >/dev/null 2>&1; true
