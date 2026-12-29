"""Creates dataclasses from the nested dictionaries of a TOML or JSON file, and the reverse.

A class only lists its attributes and their types. The functions here check the values and name the one that is wrong.
None stands for an unknown value, and find_unknowns() and fill_unknowns() work with those. An attribute may be a number,
text, an enum member (written in lower case), another dataclass, a tuple of any of these, or a dictionary with text as
keys.
"""

import dataclasses
import enum
import types
import typing

if typing.TYPE_CHECKING:
    from _typeshed import DataclassInstance

# Most quantities cannot be negative, so a number may be only if its attribute has this type.
Signed = typing.Annotated[float, "may be negative"]
# Any of the dataclasses.
Record = typing.TypeVar("Record", bound="DataclassInstance")


def find_unknowns(part: typing.Any) -> list[str]:
    """Lists the paths of the attributes that are None, such as "walls.cavity_r". Tuples are not searched.

    Args:
        part (object): A dataclass, which may contain others.

    Returns:
        list[str]: The paths, in the order of the attributes.
    """
    found = []
    for field in dataclasses.fields(part):
        value = getattr(part, field.name)
        if value is None:
            found.append(field.name)
        elif dataclasses.is_dataclass(value):
            found += [f"{field.name}.{path}" for path in find_unknowns(value)]
    return found


def fill_unknowns(known: Record, guess: Record) -> Record:
    """Fills the attributes of an object that are None.

    Args:
        known (object): The object, a dataclass.
        guess (object): Another of the same class, with values for what is unknown.

    Returns:
        object: A copy of the first object. Tuples in it are kept or replaced as a whole.
    """
    changes = {}
    for field in dataclasses.fields(known):
        mine, theirs = getattr(known, field.name), getattr(guess, field.name)
        if mine is None:
            changes[field.name] = theirs
        elif dataclasses.is_dataclass(mine) and not isinstance(mine, type):
            changes[field.name] = fill_unknowns(mine, theirs)
    return dataclasses.replace(known, **changes)


def to_dict(value: object) -> typing.Any:
    """Creates nested dictionaries, without the attributes that are unknown or have their default value.

    Args:
        value (object): A dataclass, or anything that one may contain.

    Returns:
        object: A dictionary for a dataclass, a list for a tuple, a lowercase name for an enum member, and else the
        value.
    """
    if dataclasses.is_dataclass(value):
        items = ((field, getattr(value, field.name)) for field in dataclasses.fields(value))
        return {field.name: to_dict(item) for field, item in items if item is not None and item != field.default}
    if isinstance(value, enum.Enum):
        return value.name.lower()
    if isinstance(value, dict):
        return {name: to_dict(item) for name, item in value.items()}
    return [to_dict(item) for item in value] if isinstance(value, tuple) else value


def from_dict(cls: type[Record], values: object, path: str) -> Record:
    """Creates a dataclass from a dictionary.

    Args:
        cls (type): The dataclass.
        values (dict): Its attributes by name, as read from TOML or JSON.
        path (str): What to call the object in messages, such as "building".

    Returns:
        object: An object of that class.

    Raises:
        ValueError: An attribute is unknown, missing or impossible. The message names it.
    """
    if not isinstance(values, dict):
        raise ValueError(f"{path} must be a table of attributes.")
    hints = typing.get_type_hints(cls, include_extras=True)
    if extra := set(values) - set(hints):
        raise ValueError(f"{path} has no attribute {', '.join(sorted(map(str, extra)))}. It has {', '.join(hints)}.")
    parsed = {name: _parse(hints[name], value, f"{path}.{name}") for name, value in values.items()}
    try:
        return cls(**parsed)
    except TypeError as error:
        raise ValueError(f"{path} lacks an attribute: {error}") from error
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from error


def _parse(hint: typing.Any, value: typing.Any, path: str) -> typing.Any:
    """Converts one value to the type of its attribute."""
    options = typing.get_args(hint) if typing.get_origin(hint) in (types.UnionType, typing.Union) else (hint,)
    if value is None and type(None) in options:
        return None
    for option in options:
        if isinstance(option, type) and dataclasses.is_dataclass(option):
            return from_dict(option, value, path)
        if typing.get_origin(option) is tuple:
            if not isinstance(value, list):
                raise ValueError(f"{path} must be a list.")
            return tuple(_parse(typing.get_args(option)[0], item, f"{path}[{i}]") for i, item in enumerate(value))
        if typing.get_origin(option) is dict:
            if not isinstance(value, dict):
                raise ValueError(f"{path} must be a table.")
            return {key: _parse(typing.get_args(option)[1], item, f"{path}.{key}") for key, item in value.items()}
        if isinstance(option, enum.EnumType) and isinstance(value, str):
            if value.upper() not in option.__members__:
                raise ValueError(f"{path} must be one of {', '.join(name.lower() for name in option.__members__)}.")
            return option[value.upper()]
        if option is bool and isinstance(value, bool) or option is str and isinstance(value, str):
            return value
        is_number = isinstance(value, int | float) and not isinstance(value, bool)
        # NaN fails too.
        if is_number and option in (int, float, Signed) and (0 <= value < 1e6 or option is Signed and abs(value) < 1e6):
            if option is int and value != int(value):
                continue
            return int(value) if option is int else float(value)
    raise ValueError(f"{path} cannot be {value!r}.")
