import logging
from typing import Any, Protocol

from django.db import models
from django.utils.translation import gettext_lazy as _


logger = logging.getLogger(__name__)

# Type definitions for better type safety
type ChoiceT = models.Choices
type ChoiceTuple = tuple[Any, Any]
type ChoiceList = list[ChoiceTuple]
type KeyValueDict = dict[str, str]
type ChoiceResult = KeyValueDict | list[KeyValueDict] | None


class HasChoices(Protocol):
    """Protocol for objects that have a choices attribute."""

    choices: list[ChoiceTuple]


def as_key_value(
    choice: str | ChoiceList | type[ChoiceT] | ChoiceT | HasChoices,
    value: str | None = None,
) -> ChoiceResult:
    """Convert a Django choice or choice value to a key-value dictionary.

    Args:
        choice: Can be one of:
            - A choice value (e.g., 'admin')
            - A choice instance (e.g., UserRole.ADMIN)
            - A choice class (e.g., UserRole)
            - A list of tuples (e.g., [('value1', 'Label 1'), ('value2', 'Label 2')])
            - A Django field object (with .choices attribute)
        value: Optional specific value to match when choice has multiple options

    Returns:
        Dict with 'key' and 'value' (translated) for the choice, or list of such dicts.
        Returns None if choice cannot be processed.

    Raises:
        TypeError: If choice type is not supported
        ValueError: If choice instance is invalid
    """
    if choice is None:
        return None

    # Handle Django field object case
    if hasattr(choice, "choices") and value is not None:
        return _handle_field_with_value(choice, value)

    # Handle list of tuples case
    if isinstance(choice, list):
        return _handle_choice_list(choice, value)

    # Handle Choices class (not instance)
    if isinstance(choice, type) and issubclass(choice, models.Choices):
        return _handle_choices_class(choice, value)

    # Handle Choices instance
    if isinstance(choice, models.Choices):
        return _handle_choices_instance(choice)

    # Handle string choice value
    if isinstance(choice, str):
        return _handle_string_choice(choice)

    # Unsupported choice type
    logger.warning(f"Unsupported choice type: {type(choice)}")
    return None


def _handle_field_with_value(field: HasChoices, value: str) -> KeyValueDict:
    """Handle Django field object with specific value."""
    choices_dict = dict(field.choices)
    label = choices_dict.get(value, value)
    return {"key": value, "value": str(_(label))}


def _handle_choice_list(choice_list: list[Any], value: str | None) -> ChoiceResult:
    """Handle list of choice tuples."""
    if not choice_list:
        return None

    # Validate that it's actually a list of tuples with 2 elements
    if not all(isinstance(item, tuple) and len(item) == 2 for item in choice_list):
        logger.error(f"Invalid choice list format: {choice_list}")
        return None

    if value is not None:
        # Return only the matching pair
        for choice_value, choice_label in choice_list:
            if choice_value == value:
                return {"key": str(choice_value), "value": str(_(choice_label))}

        # Fallback if no match found
        logger.warning(f"Value '{value}' not found in choice list")
        return {"key": value, "value": value}

    # Return all pairs if no specific value requested
    return [
        {"key": str(choice_value), "value": str(_(choice_label))}
        for choice_value, choice_label in choice_list
    ]


def _handle_choices_class(
    choices_class: type[ChoiceT], value: str | None
) -> ChoiceResult:
    """Handle Django Choices class."""
    if value is not None:
        try:
            # Try to find the specific choice
            choices_dict = dict(choices_class.choices)
            if value not in choices_dict:
                logger.warning(f"Value '{value}' not found in {choices_class.__name__}")
                return {"key": value, "value": value}

            label = choices_dict[value]
            return {"key": value, "value": str(_(label))}
        except (AttributeError, ValueError) as e:
            logger.error(f"Error processing choices class {choices_class}: {e}")
            return {"key": value, "value": value}

    # Return all choices if no specific value requested
    try:
        return [
            {"key": str(choice_value), "value": str(_(choice_label))}
            for choice_value, choice_label in choices_class.choices
        ]
    except AttributeError as e:
        logger.error(f"Invalid choices class {choices_class}: {e}")
        return None


def _handle_choices_instance(choice_instance: models.Choices) -> KeyValueDict:
    """Handle Django Choices instance."""
    try:
        return {
            "key": str(choice_instance.value),
            "value": str(_(choice_instance.label)),
        }
    except AttributeError as e:
        logger.error(f"Invalid choice instance {choice_instance}: {e}")
        # Fallback to string representation
        return {"key": str(choice_instance), "value": str(choice_instance)}


def _handle_string_choice(choice_str: str) -> KeyValueDict:
    """Handle string choice value as fallback."""
    logger.info(f"Processing string choice as fallback: {choice_str}")
    return {"key": choice_str, "value": choice_str}
