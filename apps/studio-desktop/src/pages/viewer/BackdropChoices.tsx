import {useTranslation} from 'react-i18next';
import { BACKDROP_PRESETS } from './types';
export function BackdropChoices({id,color,select,custom}:{id:string;color:string;select:(id:string)=>void;custom:(color:string)=>void}){
    const {t}=useTranslation();
    return <div className="wf-swatches">{BACKDROP_PRESETS.map(p=><button type="button" key={p.id} aria-pressed={id===p.id} onClick={()=>select(p.id)}>
        <span className={'wf-swatch wf-swatch-'+p.id} style={{backgroundColor:p.css.startsWith('#')?p.css:undefined}}>{id===p.id?'✓':''}</span>{t(p.labelKey,p.fallback)}
    </button>)}<label className="wf-custom-swatch"><span className="wf-swatch">{id==='custom'?'✓':''}<input type="color" aria-label={t('viewer.backdrop.custom')} value={color} onChange={e=>custom(e.target.value)}/></span>{t('viewer.backdrop.custom')}</label></div>;
}
