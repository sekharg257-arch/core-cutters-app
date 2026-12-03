#pragma once

// No Node 2 GPIOs are assigned until its exact board and wiring are verified.
#ifndef CORE_CUTTERS_PINMAP_APPROVED
#define CORE_CUTTERS_PINMAP_APPROVED 0
#endif

#define PIN_MQ2 (-1)
#define PIN_LED (-1)
#define PIN_BUZZER_DRIVER (-1)

#if CORE_CUTTERS_PINMAP_APPROVED && (PIN_MQ2 < 0 || PIN_LED < 0 || PIN_BUZZER_DRIVER < 0)
#error "Assign and electrically verify all Node 2 pins before enabling the pin map."
#endif
