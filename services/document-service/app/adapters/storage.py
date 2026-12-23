from pathlib import Path
from typing import Protocol

from ..config import Settings


class FileStorage(Protocol):
    def save(self, name: str, data: bytes, content_type: str) -> None: ...

    def read(self, name: str) -> bytes: ...

    def ping(self) -> None: ...


class FolderStorage:
    """Plain files on disk, for running a service without Azurite."""

    def __init__(self, folder: str):
        self._root = Path(folder).resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _path(self, name: str) -> Path:
        path = (self._root / name).resolve()
        if not path.is_relative_to(self._root):
            raise ValueError("the file name leaves the storage folder")
        return path

    def save(self, name: str, data: bytes, content_type: str) -> None:
        path = self._path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def read(self, name: str) -> bytes:
        return self._path(name).read_bytes()

    def ping(self) -> None:
        if not self._root.is_dir():
            raise FileNotFoundError(self._root)


class AzureBlobStorage:
    """Azure Blob Storage, or Azurite when a connection string is given."""

    def __init__(self, settings: Settings):
        from azure.storage.blob import BlobServiceClient

        if settings.storage_connection_string:
            client = BlobServiceClient.from_connection_string(settings.storage_connection_string.get_secret_value())
        else:
            from azure.identity import DefaultAzureCredential

            client = BlobServiceClient(settings.storage_account_url, credential=DefaultAzureCredential())
        self._container = client.get_container_client(settings.storage_container)
        self._create_container = bool(settings.storage_connection_string)

    def save(self, name: str, data: bytes, content_type: str) -> None:
        from azure.storage.blob import ContentSettings

        self._ensure_container()
        self._container.upload_blob(
            name, data, overwrite=True, content_settings=ContentSettings(content_type=content_type)
        )

    def read(self, name: str) -> bytes:
        return self._container.download_blob(name).readall()

    def ping(self) -> None:
        self._ensure_container()
        self._container.get_container_properties()

    def _ensure_container(self) -> None:
        """Azurite starts empty. In Azure the container is infrastructure and must exist."""
        if self._create_container:
            if not self._container.exists():
                self._container.create_container()
            self._create_container = False


def build_storage(settings: Settings) -> FileStorage:
    return (
        AzureBlobStorage(settings) if settings.storage_provider == "azure" else FolderStorage(settings.storage_folder)
    )
