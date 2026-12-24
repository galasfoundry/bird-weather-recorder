// SPDX-License-Identifier: MIT
// Phase 1 does not upload anywhere.
// There is no token, no HTTP client, and no network write.
// Turning upload on needs Robin's explicit agreement to a write token.
#pragma once

bool upload_enabled();
void upload_pending_files();
