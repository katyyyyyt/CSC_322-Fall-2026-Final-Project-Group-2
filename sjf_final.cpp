#include <iostream>
#include <fstream>
#include <vector>
#include <string>
#include <iomanip>
using namespace std;

struct Process{
    int number, arrival, service, completion;
    bool ready;
};

struct Event{
    int time;
    string type;
    int index;
};

void addEvent(vector<Event>& events, Event currentEvent){
    int i=0;
    while(i < (int)events.size() && events[i].time<=currentEvent.time){
        i++;
    }
    events.insert(events.begin()+i,currentEvent);
}

void shortestJobFirst(vector<Process> processes){
    vector<Event> events;
    int n=processes.size();
    int clock=0, finished=0;
    int executionTime = 0, switchingTime=0;
    const int switchTime=2;
    string cpuState="idle";

    for(int i=0;i<n;i++){
        processes[i].ready=false;
        processes[i].completion=0;
        addEvent(events,{processes[i].arrival,"arrival",i});
    }

    while(finished<n){
        clock = events[0].time;
        bool justFinished=false;

        while(!events.empty() && events[0].time==clock){
            Event currentEvent=events[0];
            events.erase(events.begin());

            if(currentEvent.type=="arrival"){
                processes[currentEvent.index].ready=true;
            }
            else if(currentEvent.type=="completion"){
                processes[currentEvent.index].completion=clock;
                finished++;
                cpuState="idle";
                justFinished=true;
            }
            else if(currentEvent.type=="switch"){
                cpuState="idle";
            }
        }

        if(cpuState=="idle"){
            int shortest=-1;
            for(int i=0; i<n; i++){
                if(processes[i].ready){
                    if(shortest==-1 || processes[i].service<processes[shortest].service){
                        shortest=i;
                    }
                }
            }

            if(shortest!=-1){
                if(justFinished){
                    switchingTime+=switchTime;
                    cpuState="switching";
                    addEvent(events,{clock+switchTime,"switch",-1});
                }
                else{
                    processes[shortest].ready=false;
                    cpuState="running";
                    executionTime+=processes[shortest].service;
                    addEvent(events,{clock+processes[shortest].service,"completion",shortest});
                }
            }
        }
    }

    double totalWaiting=0;
    for(int i=0;i<n;i++){
        int turnaround=processes[i].completion-processes[i].arrival;
        totalWaiting+=turnaround-processes[i].service;
    }
    double averageWaiting=totalWaiting/n;
    double efficiency=100.0*executionTime/(executionTime+switchingTime);

    cout<<"Shortest Job First (SJF) (non-preemptive):\n\n";
    cout<<fixed<<setprecision(2);
    cout<<"  Total Time: "<<clock<<" time units\n";
    cout<<"  Average Waiting Time: "<<averageWaiting<<" time units\n";
    cout<<"  CPU Efficiency: "<<efficiency<<"%\n\n";

    for(int i=0; i<n; i++){
        cout<<"  Process "<<processes[i].number<<":\n";
        cout<<"    Service time = "<<processes[i].service<<endl;
        cout<<"    Turnaround time = "<<processes[i].completion-processes[i].arrival<<"\n\n";
    }
}

int main(){
    ifstream file("input.txt");
    if(!file){
        cout<<"Could not open input.txt"<<endl;
        return 1;
    }

    int n;
    if(!(file>>n) || n<=0){
        cout<<"Invalid number of processes"<<endl;
        return 1;
    }
    vector<Process> processes(n);
    for(int i=0;i<n;i++){
        if(!(file>>processes[i].number>>processes[i].arrival>>processes[i].service)
           || processes[i].arrival<0 || processes[i].service<=0){
            cout<<"Invalid process input"<<endl;
            return 1;
        }
    }
    file.close();
    shortestJobFirst(processes);
    return 0;
}
