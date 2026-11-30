import {describe,expect,it} from 'vitest';
import * as THREE from 'three';
import {particleBirthSlots} from './motionDecor';
import {MotionPlayer,type PreparedPart} from './motionProgram';

function part(file:string, at:number, length:number, end:number):PreparedPart {
    const track=new THREE.NumberKeyframeTrack('.position[x]',[0,length],[0,end]);
    const clip=new THREE.AnimationClip(file,length,[track]);
    return {file,at,length,body:clip,prop:clip,camera:[],offset:0,speed:1,fade:0};
}
describe('authored playback',()=>{
    it('enforces the authored live-particle limit across rate and burst emissions', () => {
        const times = [...Array<number>(30).fill(0), 0.01, 0.02, 2.5];
        const slots = particleBirthSlots(times, 1, () => 2.5);
        expect(slots).toEqual([[{id: 0, start: 0, end: 2.5}, {id: 32, start: 2.5, end: 5}]]);
    });

    it('seeks both rigs and steps a single frame on the active menu segment',()=>{
        const actor=new THREE.Group(),sheep=new THREE.Group();
        const player=new MotionPlayer({parts:[part('entrance',0,4,4),part('idle',3,2,8)],loop:true,loopTail:true},actor,sheep);
        player.seek(1);
        expect(actor.position.x).toBeCloseTo(1);
        expect(actor.position.x).toEqual(sheep.position.x);
        expect(player.state().duration).toBe(4);
        player.tick(4.5);
        expect(player.state().currentTime).toBeCloseTo(.5);
        expect(player.state().duration).toBe(2);
        player.seekVisible(1);
        expect(actor.position.x).toBeCloseTo(4);
        player.stepFrame(-1);
        expect(player.paused).toBe(true);
        expect(player.time).toBeCloseTo(4-1/60);
        player.dispose();
    });
    it('crossfades overlapping segments and holds the final montage pose',()=>{
        const actor=new THREE.Group();
        const next=part('second',2,2,4);next.fade=1;
        const player=new MotionPlayer({parts:[part('first',0,4,4),next],loop:false,loopTail:false},actor);
        player.seek(2.5);
        expect(actor.position.x).toBeCloseTo(1.75);
        player.tick(5);
        expect(player.time).toBe(4);
        expect(player.paused).toBe(true);
        expect(actor.position.x).toBe(4);
        player.dispose();
    });
    it('uses the entrance fade once across repeated idle loops',()=>{
        const actor=new THREE.Group(), prop=new THREE.Group();
        const idle=part('idle',5.7184,2.5,0);
        idle.fade=1.6543;
        const player=new MotionPlayer({parts:[part('start',0,6.6667,9),idle],loop:true,loopTail:true},actor,prop);
        player.seek(idle.at+.01);
        expect(actor.position.x).toBeGreaterThan(1);
        player.tick(idle.length);
        for(let loop=0;loop<3;loop++){
            expect(actor.position.x).toBeCloseTo(0);
            expect(prop.position.x).toBeCloseTo(0);
            player.tick(idle.length);
        }
        player.seek(0);
        player.seek(idle.at+.01);
        expect(actor.position.x).toBeGreaterThan(1);
        player.dispose();
    });
});
