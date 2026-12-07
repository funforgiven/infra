# Retired zot registry

Harbor serves the private application images. The old zot namespace retains only the unmounted `images` volume. Its old listener, publisher, readers, and scheduled backups have been retired.

The last working zot manifests and credentials are in signed revision `0d6bd7b`. Existing protected copies use the zot volume format. The legacy restore verifier remains available for those copies. [Harbor](../harbor/README.md) · [Volume recovery](../velero/schedules/README.md)
