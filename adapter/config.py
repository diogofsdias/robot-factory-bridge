"""Load and validate a factory YAML config."""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError
from .model import CANONICAL_TAGS, Status

#Structure of the Factory config
@dataclass
class FactoryConfig:
    name: str
    protocol: str
    connection: dict[str, Any]
    tags: dict[str, Any]                                                                    # canonical tag -> protocol address
    status_map: dict[int, Status] = field(default_factory=dict)                             # raw -> canonical


def load_config(path: str | Path) -> FactoryConfig:
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))                              #reads text of yaml and translate to python object
    except OSError as e:                                                                    #Error if the file cannot be read for multiple reasons (file not found, permission denied, etc.)
        raise ConfigError(f"Cannot read config {path}: {e}") from e                         #Error feedback
    except yaml.YAMLError as e:
        raise ConfigError(f"Invalid YAML in {path}: {e}") from e                            #Error feedback     

    if not isinstance(raw, dict):                                                           #Check the overlall structure of the config file yaml    
        raise ConfigError(f"{path}: top level must be a mapping")                           #Error Feedback

    for key in ("name", "protocol", "connection", "tags"):                                  #cycle check of the request structure of the config file yaml
        if key not in raw:
            raise ConfigError(f"{path}: missing required key '{key}'")                      #Error feedback

    tags = raw["tags"]                                                                      #Check the overlall structure of the config file yaml
    if not isinstance(tags, dict):                                                  
        raise ConfigError(f"{path}: 'tags' must be a mapping")                              #Error feedback

    missing = sorted(set(CANONICAL_TAGS) - set(tags))                                       #Comparison of the canonical tags and the tags in the config file yaml
    if missing:
        raise ConfigError(f"{path}: tags not mapped: {', '.join(missing)}")                 #Error feedback
    unknown = sorted(set(tags) - set(CANONICAL_TAGS))                                       #Comparison of the unknown tags and the canonical tags
    if unknown:
        raise ConfigError(f"{path}: unknown canonical tags: {', '.join(unknown)}")          #Error feedback

    status_map: dict[int, Status] = {}                                                      #Checking the status map in the config file yaml
    for rawval, name in (raw.get("status_map") or {}).items():                                  
        try:
            status_map[int(rawval)] = Status[str(name).upper()]                             #Check if the name is real and number is int              
        except (KeyError, ValueError) as e:
            raise ConfigError(f"{path}: bad status_map entry {rawval!r}: {name!r}") from e  #Error feedback

    return FactoryConfig(                                                                   #Return the FactoryConfig object with the validated data from the config file yaml
        name=str(raw["name"]),
        protocol=str(raw["protocol"]),
        connection=dict(raw["connection"]),
        tags=dict(tags),
        status_map=status_map,
    )
