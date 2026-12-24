// SPDX-License-Identifier: MIT
#include "upload_stub.h"

bool upload_enabled() {
  return false;
}

void upload_pending_files() {
  // Intentionally empty. config.txt key "upload" is parsed and ignored.
}
