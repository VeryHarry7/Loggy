"""
Log Rotation Handler

Handles logs that rotate during conversation, maintaining continuity.

Problem:
  User troubleshooting at 11:55 PM, logs rotate at midnight.
  Previous context references jellyfin-20251106.log, but it's now jellyfin-20251106.log.1

Solution:
  - Track logs by content hash
  - Find rotated files (.1, .gz, renamed, moved)
  - Maintain references across rotation
"""
import os
import hashlib
import gzip
from typing import Optional, List, Dict, Tuple
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)


@dataclass
class LogFileReference:
    """Reference to a log file that can survive rotation."""
    service: str
    date: str
    original_path: str
    content_hash: str  # Hash of first 1KB for quick identification
    line_count: int
    file_size: int


class LogRotationHandler:
    """Handles log file rotation and maintains continuity."""

    # Size of content to hash for identification (1KB from start)
    HASH_SAMPLE_SIZE = 1024

    # Common rotation patterns
    ROTATION_PATTERNS = [
        '{original}.1',
        '{original}.2',
        '{original}.old',
        '{original}.gz',
        '{original}.1.gz',
        '{original}.bak',
    ]

    @staticmethod
    def calculate_content_hash(file_path: str, sample_size: int = HASH_SAMPLE_SIZE) -> Optional[str]:
        """
        Calculate hash of file's beginning for quick identification.

        Args:
            file_path: Path to log file
            sample_size: Number of bytes to hash from start

        Returns:
            SHA256 hash hex string or None if file not readable
        """
        try:
            # Handle gzipped files
            if file_path.endswith('.gz'):
                with gzip.open(file_path, 'rb') as f:
                    content = f.read(sample_size)
            else:
                with open(file_path, 'rb') as f:
                    content = f.read(sample_size)

            return hashlib.sha256(content).hexdigest()
        except (IOError, OSError) as e:
            logger.error(f"Failed to hash {file_path}: {e}")
            return None

    @staticmethod
    def create_reference(file_path: str, service: str, date: str) -> Optional[LogFileReference]:
        """
        Create a log file reference for tracking.

        Args:
            file_path: Path to log file
            service: Service name
            date: Date string (YYYYMMDD)

        Returns:
            LogFileReference or None if file not accessible
        """
        if not os.path.exists(file_path):
            return None

        try:
            content_hash = LogRotationHandler.calculate_content_hash(file_path)
            if not content_hash:
                return None

            file_size = os.path.getsize(file_path)

            # Count lines (quick estimate)
            line_count = 0
            if file_path.endswith('.gz'):
                with gzip.open(file_path, 'rb') as f:
                    line_count = sum(1 for _ in f)
            else:
                with open(file_path, 'rb') as f:
                    line_count = sum(1 for _ in f)

            return LogFileReference(
                service=service,
                date=date,
                original_path=file_path,
                content_hash=content_hash,
                line_count=line_count,
                file_size=file_size
            )
        except (IOError, OSError) as e:
            logger.error(f"Failed to create reference for {file_path}: {e}")
            return None

    @staticmethod
    def find_rotated_file(reference: LogFileReference) -> Optional[str]:
        """
        Find a log file that has been rotated.

        Searches for:
        1. Original path (might still exist)
        2. Common rotation patterns (.1, .gz, etc.)
        3. Verifies by content hash

        Args:
            reference: Original log file reference

        Returns:
            New path to rotated file or None if not found
        """
        original_path = reference.original_path
        directory = os.path.dirname(original_path)
        basename = os.path.basename(original_path)

        # Try original path first
        if os.path.exists(original_path):
            current_hash = LogRotationHandler.calculate_content_hash(original_path)
            if current_hash == reference.content_hash:
                return original_path

        # Try rotation patterns
        for pattern in LogRotationHandler.ROTATION_PATTERNS:
            rotated_path = pattern.format(original=original_path)

            if os.path.exists(rotated_path):
                current_hash = LogRotationHandler.calculate_content_hash(rotated_path)
                if current_hash == reference.content_hash:
                    logger.info(f"✓ Found rotated log: {basename} -> {os.path.basename(rotated_path)}")
                    return rotated_path

        # Check directory for any file with matching hash (in case of rename)
        try:
            for filename in os.listdir(directory):
                if reference.service not in filename:
                    continue  # Skip unrelated files

                candidate_path = os.path.join(directory, filename)

                # Skip if already checked
                if candidate_path == original_path:
                    continue

                # Check hash
                current_hash = LogRotationHandler.calculate_content_hash(candidate_path)
                if current_hash == reference.content_hash:
                    logger.info(f"✓ Found renamed log: {basename} -> {filename}")
                    return candidate_path
        except (IOError, OSError) as e:
            logger.error(f"Error scanning directory {directory}: {e}")

        logger.warning(f"✗ Could not find rotated file for {basename}")
        return None

    @staticmethod
    def find_continuation_file(
        reference: LogFileReference,
        search_directory: str
    ) -> Optional[str]:
        """
        Find the continuation of a log after rotation.

        When a log rotates:
        - Old content goes to service-20251106.log.1
        - New content starts in service-20251106.log (same name, different content)

        Args:
            reference: Original log file reference
            search_directory: Directory to search for new log

        Returns:
            Path to new log file or None
        """
        # Extract service and date from original path
        basename = os.path.basename(reference.original_path)

        # Try the same filename (common rotation behavior)
        same_name_path = os.path.join(search_directory, basename)

        if os.path.exists(same_name_path):
            current_hash = LogRotationHandler.calculate_content_hash(same_name_path)

            # Different hash = new file = continuation
            if current_hash != reference.content_hash:
                logger.info(f"✓ Found continuation log: {basename} (new content)")
                return same_name_path

        return None

    @staticmethod
    def resolve_log_references(
        references: List[LogFileReference],
        logs_directory: str
    ) -> Dict[str, str]:
        """
        Resolve multiple log references, finding rotated/continued files.

        Args:
            references: List of log file references from previous analysis
            logs_directory: Directory where logs are stored

        Returns:
            Dict mapping reference.original_path -> current_path
        """
        resolution_map = {}

        for ref in references:
            # Try to find the exact file (rotated)
            rotated_path = LogRotationHandler.find_rotated_file(ref)

            if rotated_path:
                resolution_map[ref.original_path] = rotated_path
            else:
                # Try to find continuation
                continuation_path = LogRotationHandler.find_continuation_file(ref, logs_directory)

                if continuation_path:
                    resolution_map[ref.original_path] = continuation_path
                    logger.info(f"→ Using continuation log for {os.path.basename(ref.original_path)}")
                else:
                    logger.warning(f"⚠ Could not resolve {os.path.basename(ref.original_path)}")
                    # Keep original path, let caller handle missing file
                    resolution_map[ref.original_path] = ref.original_path

        return resolution_map

    @staticmethod
    def extract_references_from_metadata(metadata: dict) -> List[LogFileReference]:
        """
        Extract log file references from analysis metadata.

        Args:
            metadata: analysis_metadata dict from message

        Returns:
            List of LogFileReference objects
        """
        references = []

        files_analyzed = metadata.get('files_analyzed', [])
        services = metadata.get('services', [])

        for filename in files_analyzed:
            # Parse filename: service-YYYYMMDD.log
            parts = filename.replace('.log', '').split('-')

            if len(parts) >= 2:
                service = '-'.join(parts[:-1])  # Everything except date
                date = parts[-1]  # Last part is date

                # Construct original path
                from app.config import settings
                file_path = os.path.join(settings.logs_aggregated_path, filename)

                # Create reference
                ref = LogRotationHandler.create_reference(file_path, service, date)
                if ref:
                    references.append(ref)

        return references

    @staticmethod
    def get_context_with_rotation_handling(
        previous_metadata: Optional[dict],
        logs_directory: str
    ) -> Tuple[List[str], Dict[str, str]]:
        """
        Get previous context, handling rotated logs.

        Args:
            previous_metadata: analysis_metadata from previous message
            logs_directory: Directory where logs are stored

        Returns:
            (list_of_available_files, resolution_map)
        """
        if not previous_metadata:
            return [], {}

        # Extract references from metadata
        references = LogRotationHandler.extract_references_from_metadata(previous_metadata)

        if not references:
            return [], {}

        # Resolve references
        resolution_map = LogRotationHandler.resolve_log_references(references, logs_directory)

        # Build list of available files
        available_files = []
        for original_path, current_path in resolution_map.items():
            if os.path.exists(current_path):
                available_files.append(current_path)

        return available_files, resolution_map

    @staticmethod
    def check_rotation_occurred(reference: LogFileReference) -> bool:
        """
        Check if a log file has been rotated since reference was created.

        Args:
            reference: Original log file reference

        Returns:
            True if rotation detected
        """
        if not os.path.exists(reference.original_path):
            return True  # File moved/renamed

        current_hash = LogRotationHandler.calculate_content_hash(reference.original_path)

        if current_hash != reference.content_hash:
            return True  # Content changed (rotated)

        return False
