"""ROS2 bridge: exposes ONE factory (through the adapter) to the ROS2 world.

Run one bridge per factory. Same code for both; only the config differs.

    python -m ros2_bridge.factory_bridge --config config/factory_a.yaml

Interfaces (namespace = factory name with '-' replaced by '_'):
  topics    /<ns>/status        std_msgs/String   IDLE | RUNNING | FAULT | ESTOPPED
            /<ns>/cycle_count   std_msgs/Int32
            /<ns>/estop         std_msgs/Bool
  services  /<ns>/start            std_srvs/Trigger
            /<ns>/stop             std_srvs/Trigger
            /<ns>/emergency_stop   std_srvs/Trigger
            /<ns>/reset_estop      std_srvs/Trigger
"""
import argparse
import logging
import sys

import rclpy
from rclpy.node import Node
from std_msgs.msg import Bool, Int32, String
from std_srvs.srv import Trigger

from adapter import Adapter
from ros2_bridge.runner import AsyncRunner, execute


class FactoryBridge(Node):                                                              #The FactoryBridge class is a ROS2 node that bridges the communication between the robot and a specific factory.
# It uses the Adapter to interact with the factory's protocol and exposes the factory's state and control services to ROS2.         
    def __init__(self, adapter: Adapter, runner: AsyncRunner, publish_hz: float = 2.0): #Takes an Adapter instance, an AsyncRunner instance, and an optional publish rate (in Hz) as input parameters. The Adapter is used to communicate with the factory, while the AsyncRunner allows running asynchronous tasks in a separate thread.
        namespace = adapter.config.name.replace("-", "_")                               #replaces the hiphens with underscrore as ROS2 does not allow hiffens
        super().__init__("bridge", namespace=namespace)                                 #Supper constructor of the Node class is called with the name "bridge" and the namespace derived from the factory's name. This sets up the ROS2 node with the appropriate name and namespace for communication.
        self.adapter = adapter                                                          #Stores the Adapter instance for later use.
        self.runner = runner                                                            #Stores the AsyncRunner instance for later use.

        self.pub_status = self.create_publisher(String, "status", 10)                   #Creates a ROS2 publisher for the factory's status, The queue size is set to 10, meaning that up to 10 messages can be buffered before being sent (basically is a delay not being a delay)
        self.pub_cycles = self.create_publisher(Int32, "cycle_count", 10)               #Creates a ROS2 publisher for the factory's cycle count, The queue size is set to 10 (basically is a delay not being a delay).
        self.pub_estop = self.create_publisher(Bool, "estop", 10)                       #Creates a ROS2 publisher for the factory's emergency stop signal. The queue size is set to 10 (basically is a delay not being a delay).
        self.create_timer(1.0 / publish_hz, self._publish_state)                        #Convert Hz in Sec, plubish rate is below explained

        self._add_trigger("start", lambda: self.adapter.start())
        self._add_trigger("stop", lambda: self.adapter.stop())
        self._add_trigger("emergency_stop", lambda: self.adapter.emergency_stop())
        self._add_trigger("reset_estop", lambda: self.adapter.set("estop", False))

        self.get_logger().info(
            f"bridging {adapter.config.name} ({adapter.config.protocol}) as /{namespace}"   #Gets the logger for the node and logs an informational message indicating that the bridge is active, along with the factory's name, protocol, and ROS2 namespace. This helps in identifying which factory is being bridged in the ROS2 environment.
        )

    def _publish_state(self) -> None:                                                            #Sets the frequency of publsihing
        try:
            snap = self.runner.call(self.adapter.snapshot())                                     #Calls the snapshot method of the adapter to retrive the current state of the factory, including status, cycle count, and emergency stop signal. The result is stored in the snap variable.
        except Exception as e:                                                                 
            self.get_logger().warning(                                                           #Catch a failure to read the factory's state and logs a warning message with the exception type and message.
                f"cannot read factory: {type(e).__name__}: {e}", throttle_duration_sec=5.0       #The warning is throttled to avoid flooding the log with repeated messages.   
            )
            return
        self.pub_status.publish(String(data=snap["status"].name))                                 #publishes the factory's status to the /<namespace>/status topic as a String message. The status is converted to its name representation (e.g., "IDLE", "RUNNING", etc.) before publishing.
        self.pub_cycles.publish(Int32(data=int(snap["cycle_count"])))                             #publishes the factory's cycle count to the /<namespace>/cycle_count topic as an Int32 message. The cycle count is converted to an integer before publishing.  
        self.pub_estop.publish(Bool(data=bool(snap["estop"])))                                    #publiches the factory's emergency stop signal to the /<namespace>/estop topic as a Bool message. The emergency stop signal is converted to a boolean value before publishing.

    def _add_trigger(self, name: str, make_coro) -> None:                                         #Robot services are implemented as ROS2 services. The _add_trigger method is a helper function that creates a ROS2 service for a specific factory action (e.g., start, stop, emergency stop, reset estop). It takes the name of the service and a callable that returns a coroutine to be executed when the service is called. 
        def handler(request, response):                                                           #Robot service handler that executes the corresponding adapter action and returns a success/failure response. 
            response.success, response.message = execute(self.runner, make_coro)                  #The handler is called when the ROS2 service is invoked. It uses the AsyncRunner to run the coroutine returned by make_coro and captures any exceptions that may occur during execution. The result of the execution (success or failure) is then set in the response object, which is sent back to the service caller.
            # Two separate log lines on purpose: rclpy raises if one line of code
            # is used with two different severities.
            if response.success:                                                                  #Feddback if the service coroutine was sucessfully executed. 
                self.get_logger().info(f"{name}: ok")
            else:
                self.get_logger().warning(f"{name}: {response.message}")                          #Feedback if the service coroutine was not sucessfully executed.     
            return response

        self.create_service(Trigger, name, handler)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="ROS2 bridge for one factory")
    parser.add_argument("--config", required=True, help="factory YAML, e.g. config/factory_a.yaml")  #Which Factory the robot will be connected to.
    parser.add_argument("--hz", type=float, default=2.0, help="state publish rate")                  #Defined the publish rate of the factory state to the ROS2 topics.

    args, ros_args = parser.parse_known_args(argv)                                                   #Sort the arguments into two groups: those that are specific to the bridge script and those that are intended for ROS2. This allows the script to handle its own arguments while passing any remaining arguments to ROS2 for further processing.               

    logging.basicConfig(level=logging.WARNING)                                                       #keep the OPC UA / Modbus libraries quiet

    rclpy.init(args=[sys.argv[0]] + ros_args)                                                        #Start the ROS2 client library with the appropriate arguments.                       
    runner = AsyncRunner()                                                                           #Starts the AsyncRunner, which creates a new asyncio event loop and starts.
    adapter = Adapter.from_config_file(args.config)                                                  #Builds te Adapter instance from a specific yaml file.                                 
    try:
        runner.call(adapter.__aenter__(), timeout=10)                                                #Connects the adapater to the facotry
    except Exception as e:                                                                           #Exeption to catch a failed connection
        print(
            f"Cannot connect to {adapter.config.name}: {type(e).__name__}: {e}\n"                    #Connection error feedback
            f"Is the simulator running?",                                                            #Simulator needs tpo be running on this model in order to create the connection.
            file=sys.stderr,            
        )
        runner.stop()
        rclpy.try_shutdown()
        return 1

    node = FactoryBridge(adapter, runner, args.hz)                                                  #Create the bridge node with the adapter, runner, and publish rate. This node will handle the communication between the robot and the factory through ROS2 topics and services.
    try:
        rclpy.spin(node)                                                                            #Keeps the node running until I interrupt with Ctrl C on the shell
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()                                                                         #kills the running node and cleans up
        try:
            runner.call(adapter.__aexit__(None, None, None), timeout=5)                             #Clean up
        except Exception:
            pass
        runner.stop()
        rclpy.try_shutdown()
    return 0


if __name__ == "__main__":                                                                          #Start the main function if the script runs it directly.        
    sys.exit(main())