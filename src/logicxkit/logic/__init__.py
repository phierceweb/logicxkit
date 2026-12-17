"""Logic Pro projects and channel strips: read them, decode them, write edited copies."""

from logicxkit.logic._binary import (  # noqa: F401
    find_blocks,
    identify_plugin,
    patch_block_floats,
    read_block_floats,
)
from logicxkit.logic.services.mixer.comp import build_comp, decode_comp  # noqa: F401
from logicxkit.logic.services.mixer.eq import build_eq, decode_eq  # noqa: F401
from logicxkit.logic.services.mixer.graft import (  # noqa: F401
    channel_info,
    graft,
    preset_labels,
    provenance,
    relabel_presets,
    set_provenance,
    seam,
)
from logicxkit.logic.services.mixer.limiter import build_limiter, decode_limiter  # noqa: F401
from logicxkit.logic.services.translate.neural import (  # noqa: F401
    find_au_plists,
    neural_states,
    read_neural,
)
from logicxkit.logic.services.translate.pst import PLUGINS, build_pst, factory_default  # noqa: F401
from logicxkit.logic.services.mixer.chain_checks import (  # noqa: F401
    describe_duplicates,
    duplicate_chain_slots,
    verify_strip_values,
)
from logicxkit.logic.services.mixer.chain_donors import (  # noqa: F401
    base_donors,
    donor_from_cst,
    find_donors,
    load_extra_donors,
    strip_chain,
    strip_params,
    strip_path,
)
from logicxkit.logic.services.mixer.chains import (  # noqa: F401
    chain_plan,
    channel_references,
    load_chain_config,
    width_plan,
)
from logicxkit.logic.services.mixer.donors import (  # noqa: F401
    donor_key,
    harvest_donors,
    load_donor_library,
)
from logicxkit.logic.services.mixer.channel_width import set_channel_format, widen_channels  # noqa: F401
from logicxkit.logic.services.mixer.insert import (  # noqa: F401
    apply_float_overrides, insert_slots, instance_offsets, relabel_slot,
)
from logicxkit.logic.services.mixer.mixer import channel_formats  # noqa: F401
from logicxkit.logic.services.mixer.slot_width import set_slot_format, slot_format  # noqa: F401
from logicxkit.logic.services.mixer.slots import set_slot_bypass, slot_bypassed, slot_index_base  # noqa: F401
from logicxkit.logic.services.stream.stream import ProjRecord, project_records  # noqa: F401
from logicxkit.logic.services.stream.validate import validate_project  # noqa: F401
from logicxkit.logic.services.arrange.project_copy import copy_project, find_project, finish_copy, undo_copy  # noqa: F401
from logicxkit.logic.services.arrange.retrack import (  # noqa: F401
    cst_references,
    missing_strips,
    retrack,
    retrack_bundle,
)
from logicxkit.logic.services.stream.records import (  # noqa: F401
    Record,
    plugin_slots,
    read_records,
    replace_slots,
    write_records,
)
from logicxkit.logic.services.project.project import analyze, read_project  # noqa: F401
from logicxkit.logic.services.mixer.spec import (  # noqa: F401
    assemble,
    build_strip,
    decode_strip,
    load_spec,
    resolve_base,
    template_path_for,
)
