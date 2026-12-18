"""Bounded, normally-off GPIO control for the SEAFLO self-parking wiper.

A GPIO pulse initiates one wipe; the motor's internal mechanism parks it.
The relay has no park-position feedback, so parking is time-based only.
"""
import logging

logger = logging.getLogger(__name__)


class WiperError(RuntimeError):
    """Wiper could not be safely commanded."""


class WiperController:
    def __init__(self, settings, *, output_factory=None):
        self.settings = settings
        self.output_factory = output_factory
        self.relay = None

    def __enter__(self):
        factory = self.output_factory
        if factory is None:
            from gpiozero import OutputDevice
            factory = OutputDevice
        try:
            # Initial LOW is essential: active-high DFR0473 relay stays OFF.
            self.relay = factory(
                self.settings["gpio_bcm"], active_high=True, initial_value=False
            )
            self.relay.off()
            logger.info("Wiper GPIO%d initialized OFF", self.settings["gpio_bcm"])
            return self
        except Exception as exc:
            if self.relay is not None:
                try:
                    self.relay.off()
                finally:
                    self.relay.close()
                    self.relay = None
            raise WiperError(f"unable to initialize wiper GPIO OFF: {exc}") from exc

    def __exit__(self, exc_type, exc, tb):
        if self.relay is not None:
            try:
                self.relay.off()
            finally:
                self.relay.close()
                self.relay = None

    def wipe_before_observation(self, stop):
        """Pulse a fixed number of times; interruptible and always release relay.

        Returns False on a shutdown request. Never claims to detect park state.
        Raises WiperError on GPIO failures; acquisition should be skipped.
        """
        if self.relay is None:
            raise WiperError("wiper GPIO is not initialized")
        if stop.is_set():
            return False
        try:
            for index in range(self.settings["wipes"]):
                if stop.is_set():
                    return False
                logger.info("Wiper pulse %d/%d", index + 1, self.settings["wipes"])
                self.relay.on()
                try:
                    if stop.wait(self.settings["pulse_seconds"]):
                        return False
                finally:
                    # Even when shutdown interrupts a pulse, relay is driven LOW.
                    self.relay.off()
                # Allow internal self-parking and mechanical settling. No feedback.
                if stop.wait(self.settings["park_wait_seconds"]):
                    return False
            return True
        except Exception as exc:
            raise WiperError(f"wiper relay operation failed: {exc}") from exc
        finally:
            try:
                self.relay.off()
            except Exception:
                logger.exception("CRITICAL: failed to switch wiper relay OFF")
