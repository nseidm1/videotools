#!/bin/sh
# Builds the macOS helpers into macos/bin. Needs Xcode or its command line tools.
set -eu
cd "$(dirname "$0")"
mkdir -p bin
for source in *.swift; do
  name="${source%.swift}"
  if [ "$name" = word-times ]; then
    swiftc -O -parse-as-library "$source" -o "bin/$name"
  else
    swiftc -O "$source" -o "bin/$name"
  fi
  echo "bin/$name"
done
