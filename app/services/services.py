"""
Services management service.
Manages monitored_services table - which services to collect logs from.
"""
import os
import subprocess
from typing import List, Optional, Dict
from datetime import datetime
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.models.schema import MonitoredService
from app.services.logs import LogService


class ServicesService:
    """Service for managing monitored services."""

    @staticmethod
    def get_all(db: Session) -> List[MonitoredService]:
        """
        Get all monitored services.
        Returns list sorted by display_name.
        """
        return db.query(MonitoredService).order_by(MonitoredService.display_name).all()

    @staticmethod
    def get_enabled(db: Session) -> List[MonitoredService]:
        """
        Get only enabled services.
        """
        return db.query(MonitoredService).filter(MonitoredService.enabled == True).all()

    @staticmethod
    def get_by_name(db: Session, name: str) -> Optional[MonitoredService]:
        """
        Get a service by name.
        """
        return db.query(MonitoredService).filter(MonitoredService.name == name).first()

    @staticmethod
    def enable(db: Session, name: str) -> MonitoredService:
        """
        Enable a service.

        Args:
            db: Database session
            name: Service name

        Returns:
            Updated service

        Raises:
            ValueError: If service not found
        """
        service = ServicesService.get_by_name(db, name)
        if not service:
            raise ValueError(f"Service '{name}' not found")

        service.enabled = True
        service.updated_at = datetime.utcnow().isoformat()
        db.commit()
        db.refresh(service)
        return service

    @staticmethod
    def disable(db: Session, name: str) -> MonitoredService:
        """
        Disable a service.

        Args:
            db: Database session
            name: Service name

        Returns:
            Updated service

        Raises:
            ValueError: If service not found
        """
        service = ServicesService.get_by_name(db, name)
        if not service:
            raise ValueError(f"Service '{name}' not found")

        service.enabled = False
        service.updated_at = datetime.utcnow().isoformat()
        db.commit()
        db.refresh(service)
        return service

    @staticmethod
    def toggle(db: Session, name: str) -> MonitoredService:
        """
        Toggle service enabled status.

        Args:
            db: Database session
            name: Service name

        Returns:
            Updated service

        Raises:
            ValueError: If service not found
        """
        service = ServicesService.get_by_name(db, name)
        if not service:
            raise ValueError(f"Service '{name}' not found")

        service.enabled = not service.enabled
        service.updated_at = datetime.utcnow().isoformat()
        db.commit()
        db.refresh(service)
        return service

    @staticmethod
    def create(
        db: Session,
        name: str,
        display_name: str,
        log_source: str,
        enabled: bool = False
    ) -> MonitoredService:
        """
        Create a new monitored service.

        Args:
            db: Database session
            name: Unique service name (used in filenames)
            display_name: Human-readable name
            log_source: Source of logs ('docker:container' or 'file:/path')
            enabled: Whether service is enabled

        Returns:
            Created service

        Raises:
            IntegrityError: If service with this name already exists
            ValueError: If log_source format is invalid
        """
        # Validate log_source format
        if not (log_source.startswith('docker:') or log_source.startswith('file:')):
            raise ValueError("log_source must start with 'docker:' or 'file:'")

        service = MonitoredService(
            name=name,
            display_name=display_name,
            log_source=log_source,
            enabled=enabled,
            created_at=datetime.utcnow().isoformat(),
            updated_at=datetime.utcnow().isoformat()
        )

        try:
            db.add(service)
            db.commit()
            db.refresh(service)
            return service
        except IntegrityError as e:
            db.rollback()
            raise IntegrityError(f"Service with name '{name}' already exists", None, None) from e

    @staticmethod
    def update(
        db: Session,
        name: str,
        display_name: Optional[str] = None,
        log_source: Optional[str] = None,
        enabled: Optional[bool] = None
    ) -> MonitoredService:
        """
        Update a service.

        Args:
            db: Database session
            name: Service name
            display_name: New display name (optional)
            log_source: New log source (optional)
            enabled: New enabled status (optional)

        Returns:
            Updated service

        Raises:
            ValueError: If service not found or log_source invalid
        """
        service = ServicesService.get_by_name(db, name)
        if not service:
            raise ValueError(f"Service '{name}' not found")

        if display_name is not None:
            service.display_name = display_name

        if log_source is not None:
            if not (log_source.startswith('docker:') or log_source.startswith('file:')):
                raise ValueError("log_source must start with 'docker:' or 'file:'")
            service.log_source = log_source

        if enabled is not None:
            service.enabled = enabled

        service.updated_at = datetime.utcnow().isoformat()
        db.commit()
        db.refresh(service)
        return service

    @staticmethod
    def delete(db: Session, name: str) -> bool:
        """
        Delete a service.

        Args:
            db: Database session
            name: Service name

        Returns:
            True if deleted, False if not found
        """
        service = ServicesService.get_by_name(db, name)
        if not service:
            return False

        db.delete(service)
        db.commit()
        return True

    @staticmethod
    def get_services_with_logs(db: Session) -> List[Dict]:
        """
        Get all services with their log metadata.

        Returns:
            List of dicts with service info and log metadata:
            [{
                'service': MonitoredService,
                'log_metadata': {...} or None,
                'has_logs': bool
            }]
        """
        services = ServicesService.get_all(db)
        log_metadata = LogService.get_log_metadata()

        result = []
        for service in services:
            metadata = log_metadata.get(service.name)
            result.append({
                'service': service,
                'log_metadata': metadata,
                'has_logs': metadata is not None and metadata.get('files', 0) > 0
            })

        return result

    @staticmethod
    def test_log_connection(db: Session, name: str) -> Dict:
        """
        Test if logs are accessible for a service.

        Args:
            db: Database session
            name: Service name

        Returns:
            Dict with test results:
            {
                'success': bool,
                'message': str,
                'log_files': List[str],
                'sample_lines': List[str]
            }
        """
        service = ServicesService.get_by_name(db, name)
        if not service:
            return {
                'success': False,
                'message': f"Service '{name}' not found",
                'log_files': [],
                'sample_lines': []
            }

        # Get available log dates
        dates = LogService.get_available_log_dates(service.name)

        if not dates:
            return {
                'success': False,
                'message': f"No log files found for {service.display_name}",
                'log_files': [],
                'sample_lines': []
            }

        # Get most recent log file
        latest_date = dates[0]
        log_path = LogService.get_log_file_path(service.name, latest_date)

        if not log_path:
            return {
                'success': False,
                'message': f"Could not access log file for {service.display_name}",
                'log_files': [f"{service.name}-{latest_date}.log (not accessible)"],
                'sample_lines': []
            }

        # Read first 10 lines as sample
        try:
            with open(log_path, 'r', encoding='utf-8', errors='ignore') as f:
                sample_lines = [f.readline().strip() for _ in range(10)]
                sample_lines = [line for line in sample_lines if line]  # Remove empty

            return {
                'success': True,
                'message': f"Successfully connected to {service.display_name} logs",
                'log_files': [f"{service.name}-{date}.log" for date in dates[:3]],  # Show recent 3
                'sample_lines': sample_lines
            }
        except Exception as e:
            return {
                'success': False,
                'message': f"Error reading logs: {str(e)}",
                'log_files': [f"{service.name}-{latest_date}.log"],
                'sample_lines': []
            }

    @staticmethod
    def detect_running_containers() -> List[Dict]:
        """
        Detect running Docker containers that could be monitored.

        Returns:
            List of dicts with container info:
            [{
                'name': str,
                'image': str,
                'status': str,
                'suggested_display_name': str
            }]
        """
        try:
            # Run docker ps to get running containers
            result = subprocess.run(
                ['docker', 'ps', '--format', '{{.Names}}|{{.Image}}|{{.Status}}'],
                capture_output=True,
                text=True,
                timeout=5
            )

            if result.returncode != 0:
                return []

            containers = []
            for line in result.stdout.strip().split('\n'):
                if not line:
                    continue

                parts = line.split('|')
                if len(parts) >= 2:
                    name = parts[0]
                    image = parts[1]
                    status = parts[2] if len(parts) > 2 else 'running'

                    # Generate suggested display name
                    display_name = name.replace('-', ' ').replace('_', ' ').title()

                    containers.append({
                        'name': name,
                        'image': image,
                        'status': status,
                        'suggested_display_name': display_name
                    })

            return containers

        except (subprocess.TimeoutExpired, FileNotFoundError, Exception):
            # Docker not available or timeout
            return []

    @staticmethod
    def get_unmonitored_containers(db: Session) -> List[Dict]:
        """
        Get running containers that are not yet in monitored_services.

        Returns:
            List of container dicts that could be added
        """
        all_containers = ServicesService.detect_running_containers()
        existing_services = {s.name for s in ServicesService.get_all(db)}

        unmonitored = [c for c in all_containers if c['name'] not in existing_services]
        return unmonitored
