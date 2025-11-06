"""
Settings management service.
Provides CRUD operations for application settings with type conversion.
"""
import json
from typing import Optional, Dict, List, Any, Union
from datetime import datetime
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.models.schema import Settings


class SettingsService:
    """Service for managing application settings."""

    @staticmethod
    def get(db: Session, key: str) -> Optional[Settings]:
        """
        Get a setting by key.
        Returns the Settings object or None if not found.
        """
        return db.query(Settings).filter(Settings.key == key).first()

    @staticmethod
    def get_value(db: Session, key: str, default: Any = None) -> Any:
        """
        Get a setting's value by key with automatic type conversion.
        Returns the typed value or default if not found.

        Examples:
            get_value(db, 'enable_inference', False) -> bool
            get_value(db, 'max_tokens_per_request', 4096) -> int
            get_value(db, 'user_context', '') -> str
        """
        setting = SettingsService.get(db, key)
        if not setting:
            return default

        return SettingsService._convert_value(setting.value, setting.data_type)

    @staticmethod
    def get_by_category(db: Session, category: str) -> List[Settings]:
        """
        Get all settings in a category.
        Returns list of Settings objects.
        """
        return db.query(Settings).filter(Settings.category == category).all()

    @staticmethod
    def get_all(db: Session) -> List[Settings]:
        """
        Get all settings.
        Returns list of Settings objects.
        """
        return db.query(Settings).all()

    @staticmethod
    def get_all_as_dict(db: Session) -> Dict[str, Any]:
        """
        Get all settings as a dictionary with typed values.
        Returns: {key: typed_value, ...}
        """
        settings = SettingsService.get_all(db)
        return {
            s.key: SettingsService._convert_value(s.value, s.data_type)
            for s in settings
        }

    @staticmethod
    def set(db: Session, key: str, value: Any, update_timestamp: bool = True) -> Settings:
        """
        Update a setting's value.
        Value will be automatically converted to string for storage.
        Creates the setting if it doesn't exist (use with caution).

        Args:
            db: Database session
            key: Setting key
            value: New value (will be converted to string)
            update_timestamp: Whether to update the updated_at timestamp

        Returns:
            Updated Settings object

        Raises:
            ValueError: If setting doesn't exist
        """
        setting = SettingsService.get(db, key)
        if not setting:
            raise ValueError(f"Setting '{key}' does not exist. Use create() to add new settings.")

        # Convert value to string based on data type
        setting.value = SettingsService._value_to_string(value, setting.data_type)

        if update_timestamp:
            setting.updated_at = datetime.utcnow().isoformat()

        db.commit()
        db.refresh(setting)
        return setting

    @staticmethod
    def create(
        db: Session,
        key: str,
        value: Any,
        category: str,
        data_type: str,
        description: Optional[str] = None
    ) -> Settings:
        """
        Create a new setting.

        Args:
            db: Database session
            key: Unique setting key
            value: Initial value
            category: Category ('service', 'context', 'app', 'ai')
            data_type: Data type ('string', 'boolean', 'json', 'integer', 'float')
            description: Optional description

        Returns:
            Created Settings object

        Raises:
            IntegrityError: If setting with this key already exists
            ValueError: If category or data_type is invalid
        """
        # Validate category and data_type
        valid_categories = ['service', 'context', 'app', 'ai']
        valid_types = ['string', 'boolean', 'json', 'integer', 'float']

        if category not in valid_categories:
            raise ValueError(f"Invalid category '{category}'. Must be one of: {valid_categories}")

        if data_type not in valid_types:
            raise ValueError(f"Invalid data_type '{data_type}'. Must be one of: {valid_types}")

        # Convert value to string
        value_str = SettingsService._value_to_string(value, data_type)

        setting = Settings(
            key=key,
            value=value_str,
            category=category,
            data_type=data_type,
            updated_at=datetime.utcnow().isoformat(),
            description=description
        )

        try:
            db.add(setting)
            db.commit()
            db.refresh(setting)
            return setting
        except IntegrityError as e:
            db.rollback()
            raise IntegrityError(f"Setting with key '{key}' already exists", None, None) from e

    @staticmethod
    def delete(db: Session, key: str) -> bool:
        """
        Delete a setting.

        Returns:
            True if setting was deleted, False if not found
        """
        setting = SettingsService.get(db, key)
        if not setting:
            return False

        db.delete(setting)
        db.commit()
        return True

    @staticmethod
    def update_user_context(db: Session, context: str) -> Settings:
        """
        Convenience method to update user context.
        """
        return SettingsService.set(db, 'user_context', context)

    @staticmethod
    def get_user_context(db: Session) -> str:
        """
        Convenience method to get user context.
        Returns empty string if not set.
        """
        return SettingsService.get_value(db, 'user_context', '')

    @staticmethod
    def is_inference_enabled(db: Session) -> bool:
        """
        Check if inference system is enabled.
        """
        return SettingsService.get_value(db, 'enable_inference', True)

    @staticmethod
    def is_preprocessing_enabled(db: Session) -> bool:
        """
        Check if log preprocessing is enabled.
        """
        return SettingsService.get_value(db, 'enable_log_preprocessing', True)

    @staticmethod
    def get_ai_provider(db: Session) -> str:
        """
        Get active AI provider.
        """
        return SettingsService.get_value(db, 'ai_provider', 'claude')

    # Internal helper methods

    @staticmethod
    def _convert_value(value_str: str, data_type: str) -> Any:
        """
        Convert string value to appropriate Python type.
        """
        if data_type == 'string':
            return value_str

        elif data_type == 'boolean':
            return value_str.lower() in ('true', '1', 'yes')

        elif data_type == 'integer':
            try:
                return int(value_str)
            except (ValueError, TypeError):
                return 0

        elif data_type == 'float':
            try:
                return float(value_str)
            except (ValueError, TypeError):
                return 0.0

        elif data_type == 'json':
            try:
                return json.loads(value_str)
            except (json.JSONDecodeError, TypeError):
                return None

        else:
            # Unknown type, return as string
            return value_str

    @staticmethod
    def _value_to_string(value: Any, data_type: str) -> str:
        """
        Convert Python value to string for storage.
        """
        if data_type == 'string':
            return str(value)

        elif data_type == 'boolean':
            return 'true' if value else 'false'

        elif data_type == 'integer':
            return str(int(value))

        elif data_type == 'float':
            return str(float(value))

        elif data_type == 'json':
            if isinstance(value, str):
                # Already a string, validate it's valid JSON
                json.loads(value)  # Raises JSONDecodeError if invalid
                return value
            else:
                return json.dumps(value)

        else:
            return str(value)
