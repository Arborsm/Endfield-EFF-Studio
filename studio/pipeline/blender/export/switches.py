"""EFF switch collection construction for reconstructed EFMI exports."""
import bpy, re, hashlib

from studio.pipeline.efmi.keymap import split_key_chord


# Keys reserved by EFF global hotkeys (reload=F10, gui=INSERT), eff_mod_switcher (F9),
# hide_uid (HOME), Windows (ALT+F4), and system keys. EFF rejects an entire mod package
# if ANY [KeySwitchN] overlaps a global shortcut!
EFF_RESERVED_KEYS={
    'F9','F10','F11','F12','INSERT','INS','HOME','END','ESCAPE','ESC','PRINTSCREEN','ALT+F4',
}
EFF_SAFE_FALLBACK_KEYS=(
    [f'CTRL+SHIFT+{i}' for i in range(1,10)]
    +[f'CTRL+ALT+{i}' for i in range(1,10)]
    +[f'SHIFT+ALT+{i}' for i in range(1,10)]
    +[f'CTRL+SHIFT+{chr(c)}' for c in range(ord('A'),ord('Z')+1)]
    +[f'CTRL+ALT+{chr(c)}' for c in range(ord('A'),ord('Z')+1)]
    +[f'CTRL+F{i}' for i in range(1,9)]
    +[f'SHIFT+F{i}' for i in range(1,9)]
    +[f'ALT+{i}' for i in range(1,10)]
    +[f'CTRL+{i}' for i in range(1,10)]
    +[f'SHIFT+{i}' for i in range(1,10)]
    +['F4','F5','F6','F7','F8']
    +[f'F{i}' for i in range(13,25)]
)
def _clean_switch_label(variable):
    raw=variable.lstrip('$')
    if '\\' in raw:
        raw=raw.rsplit('\\',1)[-1]
    raw=re.sub(r'^(?:ui_show_|zfgui_show_)','',raw,flags=re.IGNORECASE)
    raw=re.sub(r'^draw_(?:component_|c)\d+_(?:[0-9a-f]{8}_)?','',raw,flags=re.IGNORECASE)
    raw=re.sub(r'^swapvar_','',raw,flags=re.IGNORECASE)
    raw=raw.strip('_ ')
    return raw or ('EFMI_'+variable.lstrip('$').replace('\\','_'))

def efmi_key_to_eff(raw_key,used_keys,validate_key,fallback_key_offset):
    modifiers,key=split_key_chord(raw_key)
    candidate='+'.join(modifiers+[key]) if key else ''
    if candidate:
        try:
            valid=validate_key(candidate)
            if valid not in used_keys and valid.upper() not in EFF_RESERVED_KEYS:
                used_keys.add(valid)
                return valid
        except Exception:
            pass
    n=len(EFF_SAFE_FALLBACK_KEYS)
    for step in range(n):
        fallback=EFF_SAFE_FALLBACK_KEYS[(fallback_key_offset+step)%n]
        try:
            valid=validate_key(fallback)
        except Exception:
            continue
        if valid not in used_keys and valid.upper() not in EFF_RESERVED_KEYS:
            used_keys.add(valid)
            return valid
    raise RuntimeError('no available EFF fallback switch key')


def create_efmi_switch_collections(objects, switchable, use_efmi_color_switches, key_swaps, efmi_defaults, switch_overrides, validate_key, output_name):
    fallback_key_offset=int(hashlib.sha1(output_name.encode('utf-8')).hexdigest()[:8],16)%len(EFF_SAFE_FALLBACK_KEYS)
    by_variable={}
    for obj in objects:
        requirements=switchable.get(obj.name) or []
        # An object may be gated by more than one switch (e.g. `$shoe == 1 &&
        # $skirt == 0`); membership in several groups becomes several EFF
        # visibility bindings, which the addon ANDs together.
        if isinstance(requirements,tuple):
            requirements=[requirements]
        for requirement in requirements:
            try:
                variable,value=requirement
                by_variable.setdefault(variable,{}).setdefault(int(value),[]).append(obj)
            except Exception:
                continue
        if use_efmi_color_switches and obj.get('efmi_colour_variable'):
            try:
                variable=str(obj['efmi_colour_variable']); value=int(obj.get('efmi_colour_option',0))
                by_variable.setdefault(variable,{}).setdefault(value,[]).append(obj)
            except Exception:
                pass
    if not by_variable: return []

    root=next((collection for collection in bpy.context.scene.collection.children
               if collection.get('eiem_switch_root')),None)
    if root is None:
        root=bpy.data.collections.new('EFF Switches')
        root['eiem_switch_root']=True
        bpy.context.scene.collection.children.link(root)

    def variable_order(item):
        variable=item[0]
        m=re.search(r'(\d+)$',variable)
        return int(m.group(1)) if m else 9999

    used_keys=set(); switch_info=[]
    for variable,states_by_value in sorted(by_variable.items(),key=variable_order):
        info=key_swaps.get(variable,{})
        values=[int(x) for x in info.get('values',[]) if isinstance(x,(int,float))]
        for value in sorted(states_by_value):
            if value not in values: values.append(value)
        if not values: values=[0,1]
        if len(values)<2:
            if values==[1]:
                values=[0,1]
            elif values==[0]:
                values=[0,1]
            elif values==[-1]:
                values=[-1,0]
            else:
                values.append(max(values)+1)
        default_fallback=1 if (1 in states_by_value and 0 not in states_by_value and variable not in efmi_defaults) else (values[0] if values else 0)
        default=int(efmi_defaults.get(variable,default_fallback))
        if default not in values: default=values[0]
        override=switch_overrides.get(variable,{}) if isinstance(switch_overrides,dict) else {}
        key=efmi_key_to_eff(override.get('key') or info.get('key',''),used_keys,validate_key,fallback_key_offset)
        raw_label=str(override.get('label') or override.get('name') or '').strip()
        raw_label=re.sub(r'[\r\n=]+',' ',raw_label).strip()
        default_col_name=_clean_switch_label(variable)
        desired_label=raw_label or default_col_name
        # EFF_Blender writes group.name directly to [KeySwitchN] label= in mod.ini.
        # Clamp by UTF-8 byte length (Blender ID.name limit is 63 bytes) and deduplicate.
        def fit_utf8(text,max_bytes=58):
            if len(text.encode('utf-8'))<=max_bytes:
                return text
            out_chars=[]; used_b=0
            for ch in text:
                b=len(ch.encode('utf-8'))
                if used_b+b>max_bytes: break
                out_chars.append(ch); used_b+=b
            return ''.join(out_chars) or default_col_name
        base_col=fit_utf8(desired_label,58)
        col_name=base_col; suffix=2
        while col_name in bpy.data.collections:
            tag='_%d'%suffix
            col_name=fit_utf8(desired_label,58-len(tag))+tag
            suffix+=1
        label=col_name
        group=bpy.data.collections.new(col_name)
        group['eiem_switch_group']=True
        group['eiem_key']=key
        group['eiem_label']=label
        root.children.link(group)
        states={}
        for value in values:
            state=bpy.data.collections.new('value%d'%value)
            state['eiem_switch_state']=True
            state['eiem_state_value']=value
            state['eiem_default']=(value==default)
            group.children.link(state)
            states[value]=state
        group['eiem_next_state']=max(values)+1
        for value,objs in states_by_value.items():
            if value not in states: continue
            for obj in objs:
                if obj.name not in group.objects: group.objects.link(obj)
                if obj.name not in states[value].objects: states[value].objects.link(obj)
        switch_info.append({
            'variable':variable,'group':group.name,'key':key,'label':label,'source_key':info.get('key',''),
            'values':values,'default':default,
            'states':{str(value):[o.name for o in states[value].objects] for value in values},
        })
    return switch_info


