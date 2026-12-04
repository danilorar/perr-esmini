// Object-level Python bridge for the historical native AEB runner, not a new AEB algorithm.
#pragma once
#include "accsim/types.hpp"
#include <cmath>
#include <cstdlib>
#include <iostream>
#include <sstream>
#include <set>
#include <stdexcept>

namespace accsim {
inline std::pair<double,double> box_center(const ObjectState& o) {
    return {o.pose.x+std::cos(o.pose.h)*o.box.cx-std::sin(o.pose.h)*o.box.cy,
            o.pose.y+std::sin(o.pose.h)*o.box.cx+std::cos(o.pose.h)*o.box.cy};
}
inline void python_state(std::ostream& out,const ObjectState& o,double range) {
    const auto [x,y]=box_center(o);
    out<<"\tentity_"<<o.id;
    for(double v:{x,y,o.pose.z,o.pose.h,o.speed,o.velocity.x,o.velocity.y,o.velocity.z,
                  o.acceleration.x,o.acceleration.y,o.acceleration.z,o.box.length,o.box.width,o.box.height,range})
        out<<'\t'<<std::hexfloat<<v<<std::defaultfloat;
}
inline double python_number(const std::string& text) {
    char* end=nullptr;double value=std::strtod(text.c_str(),&end);
    if(end==text.c_str() || *end!='\0' || !std::isfinite(value)) throw std::runtime_error("Invalid Python perception number");
    return value;
}
inline DropoutResult apply_python_perception(const WorldTruthFrame& world,const PerceptionFrame& raw) {
    const auto [ex,ey]=box_center(world.ego);
    std::ostringstream request;
    request<<"@@PB\tS\t"<<std::hexfloat<<world.time_s<<std::defaultfloat<<'\t'<<1+world.targets.size();
    python_state(request,world.ego,0);
    for(const auto& o:world.targets) {
        const auto [x,y]=box_center(o);python_state(request,o,std::hypot(x-ex,y-ey));
    }
    std::cout<<request.str()<<std::endl;
    std::string line,cell;
    if(!std::getline(std::cin,line)) throw std::runtime_error("Python perception disconnected");
    std::vector<std::string> cells;std::istringstream stream(line);
    while(std::getline(stream,cell,'\t')) cells.push_back(cell);
    const size_t real_end=2+14*world.targets.size();
    if(cells.size()<real_end || cells[0]!="@@PB" || cells[1]!="R") throw std::runtime_error("Invalid Python perception reply");
    DropoutResult result{raw,{}};result.frame.objects.clear();
    std::set<int> ids{world.ego.id};
    for(size_t i=0;i<world.targets.size();++i) {
        const auto& truth=world.targets[i];ids.insert(truth.id);
        double v[14];for(size_t j=0;j<14;++j) v[j]=python_number(cells[2+14*i+j]);
        const int flags=static_cast<int>(v[0]);
        auto hit=std::find_if(raw.objects.begin(),raw.objects.end(),[&](const Observation& o){return o.track_id==truth.id;});
        if(hit==raw.objects.end()) continue; // Ideal sensor availability still precedes FN.
        if(!(flags&1)) {result.dropped_ids.push_back(truth.id);continue;}
        Observation observed=*hit;
        const auto [tx,ty]=box_center(truth);const double range=std::hypot(tx-ex,ty-ey);
        if((flags&2) || (flags&4) || v[1]!=range) {
            const double scale=range>1e-12?v[1]/range:0;
            const double x=(flags&2)?v[2]:ex+(tx-ex)*scale;
            const double y=(flags&2)?v[3]:ey+(ty-ey)*scale;
            const double h=(flags&4)?v[4]:observed.pose.h;
            observed.pose.h=h;
            observed.pose.x=x-std::cos(h)*observed.box.cx+std::sin(h)*observed.box.cy;
            observed.pose.y=y-std::sin(h)*observed.box.cx-std::cos(h)*observed.box.cy;
        }
        if(flags&8) {observed.speed=v[5];observed.velocity={v[6],v[7],v[8]};observed.acceleration={v[9],v[10],v[11]};}
        if(flags&16) {observed.box.length=v[12];observed.box.width=v[13];}
        result.frame.objects.push_back(observed);
    }
    if(cells.size()>real_end) {
        if(cells.size()<real_end+2 || cells[real_end]!="FP") throw std::runtime_error("Invalid FP suffix");
        const double count_value=python_number(cells[real_end+1]);
        if(count_value<0 || count_value>10000 || std::floor(count_value)!=count_value) throw std::runtime_error("Invalid FP count");
        const size_t count=static_cast<size_t>(count_value);
        if(cells.size()!=real_end+2+15*count) throw std::runtime_error("Invalid FP suffix length");
        for(size_t i=0;i<count;++i) {
            double v[15];for(size_t j=0;j<15;++j) v[j]=python_number(cells[real_end+2+15*i+j]);
            if(v[0]<1000000000 || v[0]>2147483647 || std::floor(v[0])!=v[0] || v[12]<=0 || v[13]<=0 || v[14]<=0)
                throw std::runtime_error("Invalid FP identity or dimensions");
            Observation o;o.track_id=static_cast<int>(v[0]);o.object_type=1;o.object_category=0;
            if(!ids.insert(o.track_id).second) throw std::runtime_error("Duplicate FP or real identity");
            o.pose={v[1],v[2],v[3],v[4],0,0};o.speed=v[5];
            o.velocity={v[6],v[7],v[8]};o.acceleration={v[9],v[10],v[11]};
            o.box={v[12],v[13],v[14],0,0,v[14]/2};
            result.frame.objects.push_back(o); // Perception only; never register with the world/sensor.
        }
    }
    return result;
}
inline void write_controller_input(std::ostream& out,double time,const PerceptionFrame& frame) {
    auto prefix=[&](){out<<time<<','<<frame.sequence<<','<<frame.measurement_time_s<<','<<frame.objects.size()<<',';};
    if(frame.objects.empty()) {prefix();for(int i=0;i<13;++i) out<<',';out<<'\n';}
    for(const auto& o:frame.objects) {
        prefix();
        const double x=o.pose.x+std::cos(o.pose.h)*o.box.cx-std::sin(o.pose.h)*o.box.cy;
        const double y=o.pose.y+std::sin(o.pose.h)*o.box.cx+std::cos(o.pose.h)*o.box.cy;
        out<<o.track_id<<','<<x<<','<<y<<','<<o.pose.z<<','<<o.pose.h<<','<<o.speed<<','
           <<o.velocity.x<<','<<o.velocity.y<<','<<o.box.length<<','<<o.box.width<<','<<o.box.height<<','
           <<o.object_type<<','<<o.object_category<<','<<(o.track_id>=1000000000)<<'\n';
    }
}
} // namespace accsim
