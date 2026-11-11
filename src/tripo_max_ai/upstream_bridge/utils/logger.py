import logging

logger = logging.getLogger("Tripo3dMaxBridge")

if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("[Tripo3dMaxBridge] %(levelname)s: %(message)s")
    )
    logger.addHandler(handler)

logger.setLevel(logging.DEBUG)
