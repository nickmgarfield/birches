"""Reads dataclasses from TOML or JSON and writes them back.

A class only lists its attributes and their types. The functions here check the values and name the one that is wrong.
None stands for an unknown value, and find_unknowns() and fill_unknowns() work with those. An attribute may be a number,
text, an enum member (written in lower case), another dataclass, a tuple of any of these, or a dictionary with text as
keys.
"""

import dataclasses
import enum
import json
import types
import typing

# Most quantities cannot be negative, so a number may be only if its attribute has this type.
Signed = typing.Annotated[float, "may be negative"]


def find_unknowns(part) -> list[str]:
    """Lists the paths of the attributes that are None, such as "walls.cavity_r". Tuples are not searched."""
    found = []
    for field in dataclasses.fields(part):
        value = getattr(part, field.name)
        if value is None:
            found.append(field.name)
        elif dataclasses.is_dataclass(value):
            found += [f"{field.name}.{path}" for path in find_unknowns(value)]
    return found


def fill_unknowns(known, guess):
    """Fills the attributes of one object that are None from another of the same class."""
    changes = {}
    for field in dataclasses.fields(known):
        mine, theirs = getattr(known, field.name), getattr(guess, field.name)
        if mine is None:
            changes[field.name] = theirs
        elif dataclasses.is_dataclass(mine):
            changes[field.name] = fill_unknowns(mine, theirs)
    return dataclasses.replace(known, **changes)


def to_dict(value):
    """Creates nested dictionaries, without the attributes that are unknown or have their default value."""
    if dataclasses.is_dataclass(value):
        items = ((field, getattr(value, field.name)) for field in dataclasses.fields(value))
        return {field.name: to_dict(item) for field, item in items if item is not None and item != field.default}
    if isinstance(value, enum.Enum):
        return value.name.lower()
    if isinstance(value, dict):
        return {name: to_dict(item) for name, item in value.items()}
    return [to_dict(item) for item in value] if isinstance(value, tuple) else value


def to_toml(values: dict) -> str:
    """Writes nested dictionaries as TOML, with numbers rounded to two decimals."""
    return "\n".join(_write_table(values, "")).strip() + "\n"


def _write_table(values: dict, path: str) -> list[str]:
    """Writes the values of a table, then the tables inside it, as TOML requires."""
    lines, tables = [], []
    for name, value in values.items():
        if isinstance(value, dict):
            if value:
                tables += ["", f"[{path}{name}]", *_write_table(value, f"{path}{name}.")]
        elif isinstance(value, list) and value and isinstance(value[0], dict):
            for item in value:
                tables += ["", f"[[{path}{name}]]", *_write_table(item, f"{path}{name}.")]
        else:
            value = round(value, 2) if isinstance(value, float) else value
            # JSON writes text, numbers, true and false, and lists of them just as TOML does.
            lines.append(f"{name} = {json.dumps(value)}")
    return lines + tables


def from_dict(cls, values, path: str):
    """Creates a dataclass from a dictionary, and names the attribute that is wrong if one is."""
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


def _parse(hint, value, path: str):
    """Converts one value to the type of its attribute."""
    options = typing.get_args(hint) if typing.get_origin(hint) in (types.UnionType, typing.Union) else (hint,)
    if value is None and type(None) in options:
        return None
    for option in options:
        if dataclasses.is_dataclass(option):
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
